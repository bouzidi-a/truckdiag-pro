"""Circuit test runs (stage 10).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "circuit_tests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False, index=True),
        sa.Column("test_step_id", sa.Integer(), sa.ForeignKey("test_steps.id", ondelete="SET NULL"), nullable=True),
        sa.Column("template_key", sa.String(80), nullable=False),
        sa.Column("component", sa.String(160), nullable=False, server_default=""),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("result", sa.String(16), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("circuit_tests")
