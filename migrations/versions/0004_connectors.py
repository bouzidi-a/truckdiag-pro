"""Connectors, adapter cables, connection profiles, connection tests; can_logs.connection_profile_id (stage 03).

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "diagnostic_connectors",
        sa.Column("connector_id", sa.String(64), primary_key=True),
        sa.Column("connector_name", sa.String(120), nullable=False),
        sa.Column("connector_standard", sa.String(120), nullable=False),
        sa.Column("number_of_pins", sa.Integer(), nullable=True),
        sa.Column("support_level", sa.String(32), nullable=False),
        sa.Column("pin_map", sa.JSON(), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("verification", sa.String(32), nullable=False),
        sa.Column("seed_version", sa.Integer(), nullable=False),
    )
    op.create_table(
        "adapter_cables",
        sa.Column("cable_id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("vehicle_connector_id", sa.String(64), nullable=False),
        sa.Column("interface_connector", sa.String(32), nullable=False),
        sa.Column("mapping", sa.JSON(), nullable=False),
        sa.Column("supplies_interface_power", sa.Boolean(), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("user_defined", sa.Boolean(), nullable=False),
        sa.Column("seed_version", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "connection_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("connector_id", sa.String(64), nullable=False),
        sa.Column("cable_id", sa.String(64), nullable=False),
        sa.Column("interface_type", sa.String(64), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("bitrate", sa.Integer(), nullable=False),
        sa.Column("termination", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "connection_tests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("connection_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("test_type", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
    )
    op.create_index("ix_connection_tests_session_id", "connection_tests", ["session_id"])
    op.create_index("ix_connection_tests_started_at", "connection_tests", ["started_at"])
    with op.batch_alter_table("can_logs") as batch:
        batch.add_column(sa.Column("connection_profile_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("can_logs") as batch:
        batch.drop_column("connection_profile_id")
    op.drop_index("ix_connection_tests_started_at", table_name="connection_tests")
    op.drop_index("ix_connection_tests_session_id", table_name="connection_tests")
    op.drop_table("connection_tests")
    op.drop_table("connection_profiles")
    op.drop_table("adapter_cables")
    op.drop_table("diagnostic_connectors")
