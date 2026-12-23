"""create initial tables

Revision ID: a2620b16a4ba
Revises: 
Create Date: 2026-12-23 19:12:10.007863

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'a2620b16a4ba'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Written by hand to mirror app/models.py (PLAN.md §2). Tables only; the
# default settings row is seeded by the next migration.


def upgrade() -> None:
    op.create_table(
        "settings",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("sheet_id", sa.Text(), nullable=True),
        sa.Column("sheet_tab_name", sa.Text(), server_default=sa.text("'Sheet1'"), nullable=False),
        sa.Column("col_utterance_id", sa.Text(), server_default=sa.text("'utterance_id'"), nullable=False),
        sa.Column("col_utterance_text", sa.Text(), server_default=sa.text("'utterance_text'"), nullable=False),
        sa.Column("col_speaker", sa.Text(), server_default=sa.text("'user'"), nullable=False),
        sa.Column("col_status", sa.Text(), server_default=sa.text("'status'"), nullable=False),
        sa.Column("col_drive_file_link", sa.Text(), server_default=sa.text("'drive_file_link'"), nullable=False),
        sa.Column("status_recorded_value", sa.Text(), server_default=sa.text("'recorded'"), nullable=False),
        sa.Column("drive_parent_folder_id", sa.Text(), nullable=True),
        sa.Column("drive_subfolder_pattern", sa.Text(), server_default=sa.text("'{speaker}'"), nullable=False),
        sa.Column("drive_filename_pattern", sa.Text(), server_default=sa.text("'{utterance_id}'"), nullable=False),
        sa.Column("output_format", sa.Text(), server_default=sa.text("'flac'"), nullable=False),
        sa.Column("output_sample_rate", sa.Text(), server_default=sa.text("'preserve'"), nullable=False),
        sa.Column("output_channels", sa.Text(), server_default=sa.text("'mono'"), nullable=False),
        sa.Column("mirror_to_sheet", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_settings_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_settings")),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.Text(), nullable=False),
        sa.Column("access_code", sa.Text(), nullable=False),
        sa.Column("is_admin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("speaker", name=op.f("uq_users_speaker")),
        sa.UniqueConstraint("access_code", name=op.f("uq_users_access_code")),
    )

    op.create_table(
        "recordings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utterance_id", sa.Text(), nullable=False),
        sa.Column("speaker", sa.Text(), nullable=False),
        sa.Column("drive_file_id", sa.Text(), nullable=False),
        sa.Column("drive_file_link", sa.Text(), nullable=False),
        sa.Column("output_format", sa.Text(), nullable=False),
        sa.Column("sample_rate", sa.Integer(), nullable=False),
        sa.Column("duration_seconds", sa.Numeric(), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("source", sa.Text(), server_default=sa.text("'app'"), nullable=False),
        sa.Column("client_info", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recordings")),
    )
    op.create_index(op.f("ix_recordings_utterance_id"), "recordings", ["utterance_id"])
    op.create_index(op.f("ix_recordings_speaker"), "recordings", ["speaker"])

    op.create_table(
        "error_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("utterance_id", sa.Text(), nullable=True),
        sa.Column("speaker", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_error_log")),
    )
    op.create_index(op.f("ix_error_log_resolved"), "error_log", ["resolved"])


def downgrade() -> None:
    op.drop_index(op.f("ix_error_log_resolved"), table_name="error_log")
    op.drop_table("error_log")
    op.drop_index(op.f("ix_recordings_speaker"), table_name="recordings")
    op.drop_index(op.f("ix_recordings_utterance_id"), table_name="recordings")
    op.drop_table("recordings")
    op.drop_table("users")
    op.drop_table("settings")
