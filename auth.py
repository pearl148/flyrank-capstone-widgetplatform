from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlmodel import Session

import repositories as repo
import services
from database import get_session
from errors import Unauthorized
from models import User
from security import (  # noqa: F401  (re-exported so `from auth import hash_password` still works)
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

router = APIRouter(tags=["auth"])
bearer_scheme = HTTPBearer()


class SignUpRequest(BaseModel):
    company_name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=72)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post("/signup", response_model=TokenResponse, status_code=201)
def signup(data: SignUpRequest, session: Session = Depends(get_session)):
    token = services.signup(session, data.company_name, data.email, data.password)
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
def login(credentials: LoginRequest, session: Session = Depends(get_session)):
    token = services.login(session, credentials.email, credentials.password)
    return TokenResponse(access_token=token)


def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    session: Session = Depends(get_session),
) -> User:
    payload = decode_access_token(creds.credentials)
    # Reload from the database: a deleted user is locked out immediately.
    user = repo.get_user(session, payload.get("user_id")) if payload else None
    if user is None:
        raise Unauthorized("Invalid or expired token")
    return user


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"email": user.email, "tenant_id": user.tenant_id}