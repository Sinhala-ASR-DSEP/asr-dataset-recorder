"""
Login sessions and access checks (PLAN.md §3.7). No routes here: the login /
logout routes (task 9) and the gated endpoints use these helpers.

Session design:
- The browser holds one cookie, signed with SESSION_SECRET (itsdangerous), so
  it can't be forged or edited. It carries the user's id and a fingerprint of
  their access code, never the code itself.
- Every request reloads the user from the DB. Deleting a user or removing
  is_admin takes effect immediately, not when the cookie expires.
- Changing a user's access code changes the fingerprint, which logs out
  their existing sessions.

Env vars (until the config split in task 17):
- SESSION_SECRET (required): long random string, e.g.
  `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
  Changing it logs everyone out.
- SESSION_COOKIE_SECURE (optional, default true): set to "false" only for
  local development over plain http on hosts other than localhost.
"""
from __future__ import annotations

import hashlib
import hmac
import os

from fastapi import Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_session
from .models import User

SESSION_COOKIE_NAME = "asr_session"
SESSION_MAX_AGE_SECONDS = 30 * 24 * 60 * 60  # 30 days
_SALT = "asr-recorder-session-v1"


def _session_secret() -> str:
    secret = os.environ.get("SESSION_SECRET", "")
    if len(secret) < 16:
        raise RuntimeError(
            "SESSION_SECRET is not set (or shorter than 16 characters). Generate one with: "
            'python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    return secret


def _cookie_secure() -> bool:
    return os.environ.get("SESSION_COOKIE_SECURE", "true").strip().lower() not in {"0", "false", "no"}


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_session_secret(), salt=_SALT)


def _code_fingerprint(access_code: str) -> str:
    """Keyed hash of the access code: changes when the code changes, can't be reversed."""
    return hmac.new(_session_secret().encode(), access_code.encode(), hashlib.sha256).hexdigest()[:16]


# --- credentials -----------------------------------------------------------


def authenticate(session: Session, speaker: str, access_code: str) -> User | None:
    """The user with this speaker name and access code, or None.

    The speaker name must match exactly (after trimming spaces), as it must
    match the Sheet. The code comparison is constant-time.
    """
    user = session.scalar(select(User).where(User.speaker == speaker.strip()))
    if user is None:
        return None
    if not hmac.compare_digest(user.access_code.encode(), access_code.strip().encode()):
        return None
    return user


# --- cookie ------------------------------------------------------------------


def set_session_cookie(response: Response, user: User) -> None:
    token = _serializer().dumps({"uid": user.id, "fp": _code_fingerprint(user.access_code)})
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,  # not readable from page JavaScript
        secure=_cookie_secure(),
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", secure=_cookie_secure(), httponly=True, samesite="lax")


def user_from_request(request: Request, session: Session) -> User | None:
    """The logged-in user, or None if the cookie is missing, invalid, expired or stale."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except BadSignature:  # also covers SignatureExpired
        return None
    if not isinstance(data, dict) or not isinstance(data.get("uid"), int):
        return None

    user = session.get(User, data["uid"])
    if user is None:  # deleted
        return None
    if not hmac.compare_digest(str(data.get("fp", "")), _code_fingerprint(user.access_code)):
        return None  # access code changed since login
    return user


# --- FastAPI dependencies ------------------------------------------------------


def require_user(request: Request, session: Session = Depends(get_session)) -> User:
    """Any logged-in user (contributor or admin); 401 otherwise."""
    user = user_from_request(request, session)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not logged in")
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    """A logged-in admin; 401 if not logged in, 403 if not an admin."""
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admins only")
    return user
