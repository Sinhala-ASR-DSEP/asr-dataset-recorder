"""
Read access to the single DB-backed settings row (PLAN.md §3.2).

`get_settings()` returns an immutable snapshot (`AppSettings`) and caches it,
so request handlers don't hit Neon on every call. The admin settings save
(task 20) calls `invalidate()` so the next read sees the new values.

The cache also expires after CACHE_TTL_SECONDS. With today's single uvicorn
process, invalidate() alone is enough; the TTL is a safety net for direct DB
edits or a future multi-process deploy, where invalidate() only clears the
cache of the process that handled the save.

Not to be confused with app.config.get_settings(), which holds deploy
secrets from env vars.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, fields
from datetime import datetime

from sqlalchemy import select

from . import models
from .db import get_sessionmaker

SETTINGS_ROW_ID = 1
CACHE_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class AppSettings:
    """Snapshot of the settings row. Field names match the table columns."""

    id: int
    sheet_id: str | None
    sheet_tab_name: str
    col_utterance_id: str
    col_utterance_text: str
    col_speaker: str
    col_status: str
    col_drive_file_link: str
    status_recorded_value: str
    drive_parent_folder_id: str | None
    drive_subfolder_pattern: str
    drive_filename_pattern: str
    output_format: str
    output_sample_rate: str
    output_channels: str
    mirror_to_sheet: bool
    updated_at: datetime

    @classmethod
    def from_row(cls, row: models.Settings) -> AppSettings:
        return cls(**{f.name: getattr(row, f.name) for f in fields(cls)})


class SettingsNotFoundError(RuntimeError):
    pass


_lock = threading.Lock()
_cached: AppSettings | None = None
_cached_at = 0.0


def _load() -> AppSettings:
    with get_sessionmaker()() as session:
        row = session.scalar(select(models.Settings).where(models.Settings.id == SETTINGS_ROW_ID))
        if row is None:
            raise SettingsNotFoundError(
                "The settings row (id=1) is missing. Run `alembic upgrade head` "
                "from backend/ to create and seed it."
            )
        return AppSettings.from_row(row)


def get_settings() -> AppSettings:
    """The current settings, from cache when fresh."""
    global _cached, _cached_at
    with _lock:
        if _cached is None or time.monotonic() - _cached_at > CACHE_TTL_SECONDS:
            _cached = _load()
            _cached_at = time.monotonic()
        return _cached


def invalidate() -> None:
    """Drop the cached snapshot; the next get_settings() reloads from the DB."""
    global _cached
    with _lock:
        _cached = None
