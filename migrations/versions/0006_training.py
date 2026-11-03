"""Training attempts; scan_snapshots.is_training (stage 05).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "training_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scenario_id", sa.String(80), nullable=False),
        sa.Column("scenario_version", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("hints_shown", sa.Integer(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("is_training", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_training_attempts_scenario_id", "training_attempts", ["scenario_id"])
    op.create_index("ix_training_attempts_started_at", "training_attempts", ["started_at"])
    with op.batch_alter_table("scan_snapshots") as batch:
        batch.add_column(sa.Column("is_training", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("scan_snapshots") as batch:
        batch.drop_column("is_training")
    op.drop_index("ix_training_attempts_started_at", table_name="training_attempts")
    op.drop_index("ix_training_attempts_scenario_id", table_name="training_attempts")
    op.drop_table("training_attempts")
