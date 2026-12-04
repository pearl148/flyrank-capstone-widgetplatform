
import os
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import Session

import repositories as repo
from config import BASE_URL, BUNDLE_VERSION
from errors import Conflict, Invalid, NotFound, RateLimited, Unauthorized
from geo import enrich
from models import Submission, User, Widget
from ratelimit import ip_limiter, widget_limiter
from security import create_access_token, hash_password, verify_password
from validation import validate_submission_data

UPDATABLE_WIDGET_FIELDS = {"title", "description", "fields", "button_text", "display_options"}


# ---------- accounts ----------

def _token_for(user: User) -> str:
    # tenant_id travels in the token, but endpoints still reload the user from the DB.
    return create_access_token(
        {"sub": user.email, "user_id": user.id, "tenant_id": user.tenant_id}
    )


def signup(session: Session, company_name: str, email: str, password: str) -> str:
    if repo.get_user_by_email(session, email):
        raise Conflict("Email already registered")
    try:
        user = repo.create_tenant_with_user(session, company_name, email, hash_password(password))
    except repo.DuplicateEmail:  # two signups raced; the database constraint decided
        raise Conflict("Email already registered")
    return _token_for(user)


def login(session: Session, email: str, password: str) -> str:
    user = repo.get_user_by_email(session, email)
    # One message for "no such user" and "wrong password": no user enumeration.
    if user is None or not verify_password(password, user.password_hash):
        raise Unauthorized("Invalid credentials")
    return _token_for(user)


# ---------- widgets (owner) ----------

def create_widget(session: Session, tenant_id: int, data: dict) -> Widget:
    # tenant_id always comes from the authenticated user, never from the request body
    return repo.add_widget(session, Widget(tenant_id=tenant_id, **data))


def list_widgets(session: Session, tenant_id: int) -> list[Widget]:
    return repo.list_widgets(session, tenant_id)


def get_owned_widget(session: Session, tenant_id: int, widget_id: int) -> Widget:
    widget = repo.get_owned_widget(session, tenant_id, widget_id)
    if widget is None:  # 404 for "not yours" and "doesn't exist": nothing to learn
        raise NotFound("Widget not found")
    return widget


def update_widget(session: Session, tenant_id: int, widget_id: int, changes: dict) -> Widget:
    widget = get_owned_widget(session, tenant_id, widget_id)
    changes = {k: v for k, v in changes.items() if k in UPDATABLE_WIDGET_FIELDS}
    for key, value in changes.items():
        setattr(widget, key, value)
    if changes:
        widget.version += 1  # tells caches/clients the config changed
    return repo.save_widget(session, widget)


def delete_widget(session: Session, tenant_id: int, widget_id: int) -> None:
    repo.delete_widget(session, get_owned_widget(session, tenant_id, widget_id))


def embed_snippet(widget: Widget) -> str:
    return f'<script src="{BASE_URL}/widget.{BUNDLE_VERSION}.js?id={widget.public_id}"></script>'


# ---------- widgets (public) ----------

def get_public_widget(session: Session, public_id: str) -> Widget:
    widget = repo.get_widget_by_public_id(session, public_id)
    if widget is None:
        raise NotFound("Widget not found")
    return widget


# ---------- public submission pipeline ----------

@dataclass
class SubmitResult:
    id: int
    status: str
    # (submission_id, recipient, widget_title) when a confirmation email should be sent
    notify: tuple[int, str, str] | None = None


def _status_text(status) -> str:
    return getattr(status, "value", status)


def submit(
    session: Session,
    *,
    public_id: str,
    data: dict,
    website: str | None,
    ip: str,
    idempotency_key: str | None,
) -> SubmitResult:
    # 1. per-IP rate limit, before any database work
    wait = ip_limiter.check(ip)
    if wait:
        raise RateLimited(wait)

    # 2. honeypot: a bot filled the hidden field. Look like a success, store nothing.
    if website:
        return SubmitResult(id=0, status="stored")

    # 3. which widget?
    widget = repo.get_widget_by_public_id(session, public_id)
    if widget is None:
        raise NotFound("Widget not found")

    # copy plain values now: ORM objects expire after commit/rollback
    widget_id, tenant_id = widget.id, widget.tenant_id
    widget_title, fields_def = widget.title, widget.fields

    # 4. idempotent replay: same key + same widget returns the original answer
    if idempotency_key:
        existing = repo.find_submission_by_key(session, widget_id, idempotency_key)
        if existing:
            return SubmitResult(id=existing.id, status=_status_text(existing.status))

    # 5. per-widget rate limit (only after the widget is known to exist)
    wait = widget_limiter.check(str(widget_id))
    if wait:
        raise RateLimited(wait)

    # 6. validate against the widget's own field definitions
    try:
        cleaned = validate_submission_data(fields_def, data)
    except ValueError as e:
        raise Invalid(str(e))

    # 7. enrich with geo data (never raises: worst case the result is empty)
    geo = enrich(os.getenv("GEO_DEV_IP_OVERRIDE") or ip)

    # 8. store; the unique constraint settles two simultaneous identical requests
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
        submission = repo.insert_submission(session, submission)
    except repo.DuplicateSubmission:
        existing = repo.find_submission_by_key(session, widget_id, idempotency_key) if idempotency_key else None
        if existing:
            return SubmitResult(id=existing.id, status=_status_text(existing.status))
        raise

    # 9. side effect: tell the caller to send the email AFTER responding
    notify = None
    email_field = next((n for n, r in fields_def.items() if r.get("type") == "email"), None)
    if email_field and cleaned.get(email_field):
        notify = (submission.id, cleaned[email_field], widget_title)

    return SubmitResult(id=submission.id, status=_status_text(submission.status), notify=notify)


# ---------- dashboard ----------

def dashboard_submissions(session: Session, tenant_id: int, widget_public_id: str | None, limit: int, offset: int):
    widget_pk = None
    if widget_public_id is not None:
        widget = repo.get_owned_widget_by_public_id(session, tenant_id, widget_public_id)
        if widget is None:
            raise NotFound("Widget not found")
        widget_pk = widget.id
    return repo.submissions_page(session, tenant_id, widget_pk, limit, offset)


def dashboard_stats(session: Session, tenant_id: int, days: int) -> dict:
    result = repo.stats(session, tenant_id, datetime.utcnow() - timedelta(days=days))
    result["days"] = days
    result["total"] = sum(d["count"] for d in result["by_day"])
    return result