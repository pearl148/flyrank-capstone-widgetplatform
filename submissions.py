from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

import services
from database import get_session
from notifications import send_confirmation

router = APIRouter(tags=["submissions"])


class SubmissionCreate(BaseModel):
    widget_id: str = Field(min_length=1, max_length=64)
    data: dict = Field(max_length=50)
    website: str | None = None  # honeypot: real visitors leave this empty


@router.post("/submissions", status_code=201)
def create_submission(
    body: SubmissionCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    idempotency_key: str | None = Header(default=None, max_length=64),
):
    ip = request.client.host if request.client else "unknown"
    result = services.submit(
        session,
        public_id=body.widget_id,
        data=body.data,
        website=body.website,
        ip=ip,
        idempotency_key=idempotency_key,
    )
    if result.notify:  # runs AFTER the response is sent; its failure cannot affect it
        background_tasks.add_task(send_confirmation, *result.notify)
    return {"id": result.id, "status": result.status}