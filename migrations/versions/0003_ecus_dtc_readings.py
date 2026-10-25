"""ECU discovery and DTC readings: ecus, dtc_readings (stage 02).

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ecus",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("source_address", sa.Integer(), nullable=False),
        sa.Column("name_raw", sa.String(16), nullable=True),
        sa.Column("manufacturer_code", sa.Integer(), nullable=True),
        sa.Column("function", sa.Integer(), nullable=True),
        sa.Column("identification", sa.JSON(), nullable=False),
        sa.Column("first_seen", sa.DateTime(), nullable=False),
        sa.Column("last_seen", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ecus_session_id_source_address", "ecus", ["session_id", "source_address"])
    op.create_table(
        "dtc_readings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("ecu_id", sa.Integer(), sa.ForeignKey("ecus.id"), nullable=False),
        sa.Column("dm_type", sa.String(3), nullable=False),
        sa.Column("spn", sa.Integer(), nullable=False),
        sa.Column("fmi", sa.Integer(), nullable=False),
        sa.Column("oc", sa.Integer(), nullable=False),
        sa.Column("cm", sa.Integer(), nullable=False),
        sa.Column("lamp_status", sa.JSON(), nullable=False),
        sa.Column("raw", sa.LargeBinary(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=False),
    )
    for column in ("session_id", "ecu_id", "spn", "fmi", "read_at"):
        op.create_index(f"ix_dtc_readings_{column}", "dtc_readings", [column])


def downgrade() -> None:
    for column in ("read_at", "fmi", "spn", "ecu_id", "session_id"):
        op.drop_index(f"ix_dtc_readings_{column}", table_name="dtc_readings")
    op.drop_table("dtc_readings")
    op.drop_index("ix_ecus_session_id_source_address", table_name="ecus")
    op.drop_table("ecus")
