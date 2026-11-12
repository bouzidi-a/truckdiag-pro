"""Air/brake assistant: procedure runs and per-wheel brake records (stage 11).

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "air_brake_tests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False, index=True),
        sa.Column("test_step_id", sa.Integer(), sa.ForeignKey("test_steps.id", ondelete="SET NULL"), nullable=True),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("result", sa.String(16), nullable=False, server_default=""),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "brake_wheel_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False, index=True),
        sa.Column("axle", sa.Integer(), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("chamber_type", sa.String(16), nullable=False, server_default=""),
        sa.Column("stroke_mm", sa.Float(), nullable=True),
        sa.Column("slack_type", sa.String(16), nullable=False, server_default=""),
        sa.Column("free_stroke_mm", sa.Float(), nullable=True),
        sa.Column("result", sa.String(16), nullable=False, server_default=""),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("brake_wheel_records")
    op.drop_table("air_brake_tests")
