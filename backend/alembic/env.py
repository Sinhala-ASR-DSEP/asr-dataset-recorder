"""
Alembic environment for the ASR recorder.

The connection comes from app.db (DATABASE_URL, normalized to psycopg v3,
Neon-pooler settings) so migrations and the app connect the same way.
For local runs, backend/.env is loaded first; real environment variables win.

Run from anywhere (alembic.ini resolves paths relative to itself):
    alembic -c backend/alembic.ini upgrade head
or, from backend/:
    alembic upgrade head
"""
from __future__ import annotations

import os
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env", override=False)

from app.db import _database_url, get_engine  # noqa: E402
from app.models import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout (`alembic upgrade head --sql`) without connecting.

    Only the dialect matters here, so a placeholder URL is used when
    DATABASE_URL isn't set.
    """
    url = _database_url() if os.environ.get("DATABASE_URL") else "postgresql+psycopg://"
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with get_engine().connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
