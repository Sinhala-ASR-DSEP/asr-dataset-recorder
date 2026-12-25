"""
Login / logout / current-user API (PLAN.md §3.7, task 9).

These live under /api like every other endpoint (the Vite dev proxy forwards
only /api). The /login *page* itself is frontend work (task 10).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import auth
from .db import get_session
from .models import User

router = APIRouter(prefix="/api", tags=["auth"])


class LoginIn(BaseModel):
    speaker: str
    access_code: str


class MeOut(BaseModel):
    speaker: str
    is_admin: bool


def _me(user: User) -> MeOut:
    return MeOut(speaker=user.speaker, is_admin=user.is_admin)


@router.post("/login")
def login(body: LoginIn, response: Response, session: Session = Depends(get_session)) -> MeOut:
    user = auth.authenticate(session, body.speaker, body.access_code)
    if user is None:
        # Same message for unknown name and wrong code: don't reveal which names exist.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect name or access code")
    auth.set_session_cookie(response, user)
    return _me(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def logout() -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    auth.clear_session_cookie(response)
    return response


@router.get("/me")
def me(user: User = Depends(auth.require_user)) -> MeOut:
    return _me(user)
