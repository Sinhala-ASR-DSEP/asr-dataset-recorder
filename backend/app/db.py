"""
Database connection layer (Neon Postgres).

Provides the SQLAlchemy engine, a session factory, and a FastAPI-friendly
`get_session` dependency. Models and migrations live elsewhere (app/models.py,
alembic/); this module only owns the connection.

`DATABASE_URL` is read from the environment directly for now. It should be
Neon's *pooled* connection string, e.g.
    postgresql+psycopg://user:pass@ep-xxx-pooler.region.aws.neon.tech/dbname?sslmode=require
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Provide Neon's pooled connection string, "
            "e.g. postgresql+psycopg://USER:PASS@HOST-pooler.REGION.aws.neon.tech/"
            "DB?sslmode=require"
        )
    # Accept the bare postgres:// / postgresql:// forms and force the psycopg
    # (v3) driver, since that's what we depend on.
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping guards against connections dropped by Neon's autosuspend.
    # Neon's pooler (PgBouncer, transaction mode) doesn't support server-side
    # prepared statement caching, so disable it.
    return create_engine(
        _database_url(),
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={"prepare_threshold": None},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: yields a session and always closes it."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
