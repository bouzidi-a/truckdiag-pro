"""connection_profiles.device: the real adapter channel a profile uses, e.g. "PCAN_USBBUS1" (stage 07).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("connection_profiles") as batch:
        batch.add_column(sa.Column("device", sa.String(80), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("connection_profiles") as batch:
        batch.drop_column("device")
