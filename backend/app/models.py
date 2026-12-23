"""
SQLAlchemy ORM models (Neon Postgres). Schema per PLAN.md §2.

The database stores metadata only: settings, user accounts, recording
tracking records and an admin-visible error log. Audio never goes in the DB;
recordings hold only their Drive file ID/link.

Note: `Settings` here is the DB-backed runtime config row and is unrelated to
`app.config.Settings` (deploy secrets from env). Import this module as
`from app import models` and refer to `models.Settings` to keep them apart.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable, explicit constraint names so Alembic migrations are deterministic.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _text_default(value: str) -> Any:
    return text(f"'{value}'")


class Settings(Base):
    """Single editable config row (id=1). Shaped so a project_id can be added later."""

    __tablename__ = "settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    # No sequence: the row is always inserted explicitly with id=1.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)

    # Google Sheet source. Nullable: a fresh deployment fills these in via the admin UI.
    sheet_id: Mapped[str | None] = mapped_column(Text)
    sheet_tab_name: Mapped[str] = mapped_column(Text, server_default=_text_default("Sheet1"))

    # Column-name mapping (logical field -> actual Sheet header). See PLAN.md §2.1.
    col_utterance_id: Mapped[str] = mapped_column(Text, server_default=_text_default("utterance_id"))
    col_utterance_text: Mapped[str] = mapped_column(Text, server_default=_text_default("utterance_text"))
    col_speaker: Mapped[str] = mapped_column(Text, server_default=_text_default("user"))
    col_status: Mapped[str] = mapped_column(Text, server_default=_text_default("status"))
    col_drive_file_link: Mapped[str] = mapped_column(
        Text, server_default=_text_default("drive_file_link")
    )
    status_recorded_value: Mapped[str] = mapped_column(Text, server_default=_text_default("recorded"))

    # Google Drive storage.
    drive_parent_folder_id: Mapped[str | None] = mapped_column(Text)
    drive_subfolder_pattern: Mapped[str] = mapped_column(Text, server_default=_text_default("{speaker}"))
    drive_filename_pattern: Mapped[str] = mapped_column(
        Text, server_default=_text_default("{utterance_id}")
    )

    # Audio output (ffmpeg is the source of truth).
    output_format: Mapped[str] = mapped_column(Text, server_default=_text_default("flac"))
    output_sample_rate: Mapped[str] = mapped_column(Text, server_default=_text_default("preserve"))
    output_channels: Mapped[str] = mapped_column(Text, server_default=_text_default("mono"))

    mirror_to_sheet: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class User(Base):
    """Contributors and admins (admins are users with is_admin = true)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Must exactly match the Sheet's speaker column value; unique login/folder key.
    speaker: Mapped[str] = mapped_column(Text, unique=True)
    # Plaintext by design (trusted internal contributors) — see PLAN.md §2 notes.
    access_code: Mapped[str] = mapped_column(Text, unique=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Recording(Base):
    """One row per saved recording — always written; the source of truth."""

    __tablename__ = "recordings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    utterance_id: Mapped[str] = mapped_column(Text, index=True)
    # Plain text, no FK: backfilled rows may name speakers without a user account.
    speaker: Mapped[str] = mapped_column(Text, index=True)
    drive_file_id: Mapped[str] = mapped_column(Text)
    drive_file_link: Mapped[str] = mapped_column(Text)
    output_format: Mapped[str] = mapped_column(Text)
    sample_rate: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[Decimal | None] = mapped_column(Numeric)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source: Mapped[str] = mapped_column(Text, server_default=_text_default("app"))  # "app" | "backfill"
    client_info: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class ErrorLog(Base):
    """Admin-visible failures (Drive upload, Sheet mirror, conversion, ...)."""

    __tablename__ = "error_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)  # "drive_upload" | "sheet_mirror" | "convert" | ...
    utterance_id: Mapped[str | None] = mapped_column(Text)
    speaker: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), index=True)
