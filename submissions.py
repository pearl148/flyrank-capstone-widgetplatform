import os

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from database import get_session
from geo import enrich
from models import Submission, Widget
from notifications import send_confirmation
from ratelimit import ip_limiter, widget_limiter
from validation import validate_submission_data

router = APIRouter(tags=["submissions"])


class SubmissionCreate(BaseModel):
    widget_id: str = Field(min_length=1, max_length=64)
    data: dict = Field(max_length=50)
    website: str | None = None  # honeypot: real visitors leave this empty


def find_existing(session: Session, widget_id: int, key: str):
    return session.exec(
        select(Submission).where(
            Submission.widget_id == widget_id,
            Submission.idempotency_key == key,
        )
    ).first()


def too_many_requests(wait: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Too many requests. Please try again later.",
        headers={"Retry-After": str(wait)},
    )


@router.post("/submissions", status_code=201)
def create_submission(
    body: SubmissionCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    idempotency_key: str | None = Header(default=None, max_length=64),
):
    ip = request.client.host if request.client else "unknown"

    # 1. IP rate limit, before any DB work
    wait = ip_limiter.check(ip)
    if wait:
        raise too_many_requests(wait)

    # 2. Honeypot: a non-empty value means a bot filled the hidden field.
    #    Return a response shaped like a success, store nothing.
    if body.website:
        return {"id": 0, "status": "stored"}

    # 3. Widget lookup (public_id, no tenant filter: this endpoint is public)
    widget = session.exec(select(Widget).where(Widget.public_id == body.widget_id)).first()
    if widget is None:
        raise HTTPException(status_code=404, detail="Widget not found")

    # Capture plain values now. ORM objects expire after commit/rollback.
    widget_id = widget.id
    tenant_id = widget.tenant_id
    widget_title = widget.title
    fields_def = widget.fields

    # 4. Idempotent replay: same key for the same widget returns the original answer.
    #    Returns early, so no validation, no geo lookup, and no second email.
    if idempotency_key:
        existing = find_existing(session, widget_id, idempotency_key)
        if existing:
            return {"id": existing.id, "status": existing.status}

    # 5. Per-widget rate limit, keyed on the internal id (only after the widget exists)
    widget_wait = widget_limiter.check(str(widget_id))
    if widget_wait:
        raise too_many_requests(widget_wait)

    # 6. Validate against the widget's own field definitions
    try:
        cleaned = validate_submission_data(fields_def, body.data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    # 7. Enrich with geo data. enrich() never raises: worst case is an empty result.
    geo_ip = os.getenv("GEO_DEV_IP_OVERRIDE") or ip
    geo = enrich(geo_ip)

    # 8. Store. The unique constraint on (widget_id, idempotency_key) is the real
    #    guarantee: two simultaneous requests with the same key can both pass the
    #    check above, but only one insert can win.
    submission = Submission(
        tenant_id=tenant_id,
        widget_id=widget_id,
        data=cleaned,
        ip_address=ip,
        country=geo.country,
        city=geo.city,
        idempotency_key=idempotency_key,
    )
    try:
        session.add(submission)
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = find_existing(session, widget_id, idempotency_key) if idempotency_key else None
        if existing:
            return {"id": existing.id, "status": existing.status}
        raise  # a different integrity problem: let it surface
    session.refresh(submission)
    submission_id = submission.id

    # 9. Safe side effect: queue the confirmation email AFTER the commit.
    #    It runs after the response is sent, and its failure cannot affect it.
    email_field = next(
        (name for name, rules in fields_def.items() if rules.get("type") == "email"),
        None,
    )
    if email_field and cleaned.get(email_field):
        background_tasks.add_task(
            send_confirmation, submission_id, cleaned[email_field], widget_title
        )

    return {"id": submission_id, "status": submission.status}