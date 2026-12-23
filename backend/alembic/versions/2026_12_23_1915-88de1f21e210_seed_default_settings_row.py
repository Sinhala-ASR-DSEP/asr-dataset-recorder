"""seed default settings row

Revision ID: 88de1f21e210
Revises: a2620b16a4ba
Create Date: 2026-12-23 19:15:40.037826

Inserts the single settings row (id=1).

One-time convenience for the ORIGINAL deployment (PLAN.md §5): any of the
legacy env vars below that are set (in the environment or backend/.env, which
alembic/env.py loads) are copied into the row, so the current Sheet/Drive
config and column mapping survive the move off env-based config.

Fresh deployments have none of these set: the row gets the table's server
defaults, sheet_id / drive_parent_folder_id stay NULL, and the admin fills
them in via the settings UI (PLAN.md §2.2).
"""
import os
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '88de1f21e210'
down_revision: Union[str, None] = 'a2620b16a4ba'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Legacy env var -> settings column. Note COL_USER maps to col_speaker.
LEGACY_ENV_TO_COLUMN = {
    "SHEET_ID": "sheet_id",
    "SHEET_TAB_NAME": "sheet_tab_name",
    "DRIVE_PARENT_FOLDER_ID": "drive_parent_folder_id",
    "COL_UTTERANCE_ID": "col_utterance_id",
    "COL_UTTERANCE_TEXT": "col_utterance_text",
    "COL_USER": "col_speaker",
    "COL_STATUS": "col_status",
    "COL_DRIVE_FILE_LINK": "col_drive_file_link",
    "STATUS_RECORDED_VALUE": "status_recorded_value",
}

# Lightweight table stub: migrations must not import app.models, which will
# keep changing after this revision.
settings_table = sa.table(
    "settings",
    sa.column("id", sa.Integer),
    *(sa.column(col, sa.Text) for col in LEGACY_ENV_TO_COLUMN.values()),
)


def _legacy_values() -> dict[str, str]:
    values = {}
    for env_name, column in LEGACY_ENV_TO_COLUMN.items():
        raw = os.environ.get(env_name, "").strip()
        if raw:  # unset or blank -> keep the column's server default
            values[column] = raw
    return values


def upgrade() -> None:
    op.execute(sa.insert(settings_table).values(id=1, **_legacy_values()))


def downgrade() -> None:
    op.execute(sa.delete(settings_table).where(settings_table.c.id == 1))
