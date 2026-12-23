"""
Access-code generation for user logins (PLAN.md §2 notes).

Codes are short and human-friendly because a trusted group types them by
hand: 6 lowercase letters/digits, e.g. "k7m2qx". Look-alike characters
(0/o, 1/l/i) are left out so a code read aloud or off a screen can't be
mistyped. That leaves 31 symbols, ~887 million possible codes.

Codes come from `secrets` (not `random`), and uniqueness is checked against
the `users` table. The UNIQUE constraint on users.access_code is still the
final guard against a race between check and insert.
"""
from __future__ import annotations

import secrets

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from .models import User

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
CODE_LENGTH = 6
MAX_ATTEMPTS = 20


def random_code(length: int = CODE_LENGTH) -> str:
    """A random code, not checked for uniqueness."""
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def code_in_use(session: Session, code: str) -> bool:
    return session.scalar(select(exists().where(User.access_code == code))) or False


def generate_unique_code(session: Session, length: int = CODE_LENGTH) -> str:
    """A random code that no existing user has.

    A collision is very unlikely at this scale, so running out of attempts
    means something is wrong (e.g. a broken alphabet) and raises.
    """
    for _ in range(MAX_ATTEMPTS):
        code = random_code(length)
        if not code_in_use(session, code):
            return code
    raise RuntimeError(f"Could not generate a unique access code after {MAX_ATTEMPTS} attempts")
