from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session

import services
from auth import get_current_user
from database import get_session
from models import User, WidgetType

router = APIRouter(prefix="/widgets", tags=["widgets"])


class WidgetCreate(BaseModel):
    type: WidgetType
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    fields: dict
    button_text: str = Field(min_length=1, max_length=40)
    display_options: dict = {}


class WidgetUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    fields: dict | None = None
    button_text: str | None = Field(default=None, min_length=1, max_length=40)
    display_options: dict | None = None


@router.post("", status_code=201)
def create_widget(data: WidgetCreate, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return services.create_widget(session, user.tenant_id, data.model_dump())


@router.get("")
def list_widgets(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return services.list_widgets(session, user.tenant_id)


@router.get("/{widget_id}")
def get_widget(widget_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return services.get_owned_widget(session, user.tenant_id, widget_id)


@router.put("/{widget_id}")
def update_widget(widget_id: int, data: WidgetUpdate, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    # exclude_unset: only what the client sent. exclude_none: an explicit null is ignored, not a 500.
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    return services.update_widget(session, user.tenant_id, widget_id, changes)


@router.delete("/{widget_id}", status_code=204)
def delete_widget(widget_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    services.delete_widget(session, user.tenant_id, widget_id)


@router.get("/{widget_id}/embed")
def get_embed_snippet(widget_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    widget = services.get_owned_widget(session, user.tenant_id, widget_id)
    return {"snippet": services.embed_snippet(widget)}