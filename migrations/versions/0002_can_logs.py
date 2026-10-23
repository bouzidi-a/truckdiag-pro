"""Raw CAN recordings: can_logs (stage 01).

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-21
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "can_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("interface", sa.String(64), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("bitrate", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("file_path", sa.String(1024), nullable=False),
        sa.Column("frame_count", sa.Integer(), nullable=False),
    )
    op.create_index("ix_can_logs_session_id", "can_logs", ["session_id"])
    op.create_index("ix_can_logs_started_at", "can_logs", ["started_at"])


def downgrade() -> None:
    op.drop_index("ix_can_logs_started_at", table_name="can_logs")
    op.drop_index("ix_can_logs_session_id", table_name="can_logs")
    op.drop_table("can_logs")
