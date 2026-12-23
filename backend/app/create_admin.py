"""
One-off bootstrap: create an admin user so someone can log in and manage
everyone else from the admin UI (PLAN.md §5, "First admin bootstrap").

Run from the backend/ directory with the venv activated, after
`alembic upgrade head`:
    python -m app.create_admin "Speaker Name"
    python -m app.create_admin "Speaker Name" --code mycode   # manual code

The speaker name must exactly match the value in the Sheet's speaker column,
so this admin's utterances show up when they record. The access code is
printed once; access codes are stored in plaintext (an accepted tradeoff, see
PLAN.md §2), so it can be looked up again in the users table if lost.

DATABASE_URL comes from the environment or backend/.env.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

from sqlalchemy import select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from .access_codes import code_in_use, generate_unique_code  # noqa: E402
from .db import get_sessionmaker  # noqa: E402
from .models import User  # noqa: E402


def create_admin(speaker: str, code: str | None = None) -> str:
    """Insert an admin user and return their access code. Raises ValueError on bad input."""
    speaker = speaker.strip()
    if not speaker:
        raise ValueError("Speaker name must not be blank.")
    if code is not None:
        code = code.strip()
        if not code:
            raise ValueError("--code must not be blank.")

    with get_sessionmaker()() as session:
        if session.scalar(select(User).where(User.speaker == speaker)):
            raise ValueError(f"A user named {speaker!r} already exists.")
        if code is None:
            code = generate_unique_code(session)
        elif code_in_use(session, code):
            raise ValueError("That access code is already in use; pick another or omit --code.")

        session.add(User(speaker=speaker, access_code=code, is_admin=True))
        try:
            session.commit()
        except IntegrityError as exc:  # lost a race with a concurrent insert
            session.rollback()
            raise ValueError("Speaker name or access code was taken concurrently; try again.") from exc
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create an admin user.")
    parser.add_argument("speaker", help="Speaker name; must match the Sheet's speaker column exactly.")
    parser.add_argument("--code", help="Use this access code instead of an auto-generated one.")
    args = parser.parse_args(argv)

    try:
        code = create_admin(args.speaker, args.code)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Created admin {args.speaker.strip()!r}.")
    print(f"Access code: {code}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
