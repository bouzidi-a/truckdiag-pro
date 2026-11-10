"""Vehicle-profile cache, vehicles.profile_id, fault_guidance.profile_key (stage 09).

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-10
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vehicle_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(80), nullable=False, unique=True),
        sa.Column("brand", sa.String(80), nullable=False),
        sa.Column("model_family", sa.String(120), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("is_user", sa.Boolean(), nullable=False),
        sa.Column("loaded_at", sa.DateTime(), nullable=False),
    )
    with op.batch_alter_table("vehicles") as batch:
        batch.add_column(sa.Column("profile_id", sa.Integer(), nullable=True))
    with op.batch_alter_table("fault_guidance") as batch:
        batch.add_column(sa.Column("profile_key", sa.String(80), nullable=True))
    op.create_index("ix_fault_guidance_profile_key", "fault_guidance", ["profile_key"])


def downgrade() -> None:
    op.drop_index("ix_fault_guidance_profile_key", table_name="fault_guidance")
    with op.batch_alter_table("fault_guidance") as batch:
        batch.drop_column("profile_key")
    with op.batch_alter_table("vehicles") as batch:
        batch.drop_column("profile_id")
    op.drop_table("vehicle_profiles")
