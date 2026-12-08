from typing import Optional
from datetime import datetime
from sqlmodel import SQLModel, Field
from sqlalchemy import Column, JSON
from sqlalchemy import Column, JSON, UniqueConstraint
from enum import Enum
import secrets

def generate_public_id() -> str:
    return secrets.token_urlsafe(8)

class Tenant(SQLModel, table=True):
    id:Optional[int]= Field(default=None, primary_key=True)
    name:str
    created_at:datetime = Field(default_factory=datetime.utcnow)

class User(SQLModel, table=True):
    id:Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int=Field(foreign_key="tenant.id", index=True)
    email: str=Field(unique=True, index=True)
    password_hash: str
    created_at: datetime = Field(default_factory=datetime.utcnow)

class WidgetType(str, Enum):
    SignUp_Form = "signup_form"
    CTA = "cta"
    Popover = "popover"


class Widget(SQLModel, table = True):
    id: Optional[int] = Field(primary_key=True, default=None)
    tenant_id: int = Field(foreign_key="tenant.id",index= True)
    type: WidgetType
    title: str
    description: str
    fields: dict = Field(sa_column=Column(JSON))
    button_text: str
    display_options:dict = Field(sa_column=Column(JSON))
    version : int = Field(default=1)
    public_id: str = Field(default_factory=generate_public_id, unique=True, index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)

class SubmissionStatus(str,Enum):
    Stored = "stored"
    Rejected = "rejected"
    
class Submission(SQLModel, table= True):
    __table_args__ = (
        UniqueConstraint("widget_id", "idempotency_key", name="uq_submission_widget_idem"),
        )
    id: Optional[int]= Field(primary_key = True, default= None)
    widget_id: int = Field(foreign_key="widget.id", index= True)
    tenant_id: int = Field(foreign_key="tenant.id", index= True)
    data: dict = Field(sa_column= Column(JSON))
    ip_address: str
    country:Optional[str] = Field(default=None)
    city: Optional[str]= Field(default=None)
    status: SubmissionStatus = Field(default=SubmissionStatus.Stored)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    idempotency_key: Optional[str] = Field(default=None, max_length=64)
