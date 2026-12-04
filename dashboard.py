from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlmodel import Session

import services
from auth import get_current_user
from database import get_session
from models import User

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class SubmissionOut(BaseModel):
    id: int
    widget_public_id: str
    widget_title: str
    data: dict
    country: str | None
    city: str | None
    created_at: datetime


class SubmissionPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[SubmissionOut]


@router.get("/submissions", response_model=SubmissionPage)
def list_submissions(
    widget: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    total, rows = services.dashboard_submissions(session, user.tenant_id, widget, limit, offset)
    items = [
        SubmissionOut(
            id=s.id, widget_public_id=w.public_id, widget_title=w.title,
            data=s.data, country=s.country, city=s.city, created_at=s.created_at,
        )
        for s, w in rows
    ]
    return SubmissionPage(total=total, limit=limit, offset=offset, items=items)


@router.get("/stats")
def stats(
    days: int = Query(30, ge=1, le=365),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return services.dashboard_stats(session, user.tenant_id, days)