"""Fault knowledge base, user notes and immutable scan snapshots (stage 04).

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fmi_definitions",
        sa.Column("fmi", sa.Integer(), primary_key=True),
        sa.Column("name_en", sa.String(160), nullable=False),
        sa.Column("name_fr", sa.String(160), nullable=False),
        sa.Column("description_en", sa.Text(), nullable=False),
        sa.Column("description_fr", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("seed_version", sa.Integer(), nullable=False),
    )
    op.create_table(
        "spn_definitions",
        sa.Column("spn", sa.Integer(), primary_key=True),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_fr", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(48), nullable=True),
        sa.Column("system", sa.String(48), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column("verification_status", sa.String(40), nullable=False),
        sa.Column("licence_note", sa.Text(), nullable=False),
        sa.Column("user_entered", sa.Boolean(), nullable=False),
        sa.Column("seed_version", sa.Integer(), nullable=True),
    )
    op.create_index("ix_spn_definitions_spn", "spn_definitions", ["spn"])
    op.create_table(
        "fault_guidance",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("spn", sa.Integer(), nullable=False),
        sa.Column("fmi", sa.Integer(), nullable=True),
        sa.Column("profile", sa.String(80), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False),
        sa.Column("affected_system", sa.String(48), nullable=False),
        sa.Column("diagnostic_categories", sa.JSON(), nullable=False),
        sa.Column("checks_en", sa.JSON(), nullable=False),
        sa.Column("checks_fr", sa.JSON(), nullable=False),
        sa.Column("tools_en", sa.JSON(), nullable=False),
        sa.Column("tools_fr", sa.JSON(), nullable=False),
        sa.Column("warnings_en", sa.JSON(), nullable=False),
        sa.Column("warnings_fr", sa.JSON(), nullable=False),
        sa.Column("related_spns", sa.JSON(), nullable=False),
        sa.Column("wiring_diagram_reference", sa.Text(), nullable=True),
        sa.Column("service_manual_reference", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("verification_status", sa.String(40), nullable=False),
        sa.Column("seed_version", sa.Integer(), nullable=True),
        sa.UniqueConstraint("spn", "fmi", "profile", name="uq_fault_guidance_key"),
    )
    op.create_index("ix_fault_guidance_spn", "fault_guidance", ["spn"])
    op.create_index("ix_fault_guidance_fmi", "fault_guidance", ["fmi"])
    op.create_table(
        "user_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=True),
        sa.Column("spn", sa.Integer(), nullable=False),
        sa.Column("fmi", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
    )
    for name, column in (
        ("ix_user_notes_session_id", "session_id"),
        ("ix_user_notes_vehicle_id", "vehicle_id"),
        ("ix_user_notes_spn", "spn"),
        ("ix_user_notes_created_at", "created_at"),
    ):
        op.create_index(name, "user_notes", [column])
    op.create_table(
        "scan_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("connection_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False, unique=True),
    )
    for name, column in (
        ("ix_scan_snapshots_session_id", "session_id"),
        ("ix_scan_snapshots_connection_id", "connection_id"),
        ("ix_scan_snapshots_created_at", "created_at"),
    ):
        op.create_index(name, "scan_snapshots", [column])


def downgrade() -> None:
    for name in (
        "ix_scan_snapshots_created_at",
        "ix_scan_snapshots_connection_id",
        "ix_scan_snapshots_session_id",
    ):
        op.drop_index(name, table_name="scan_snapshots")
    op.drop_table("scan_snapshots")
    for name in (
        "ix_user_notes_created_at",
        "ix_user_notes_spn",
        "ix_user_notes_vehicle_id",
        "ix_user_notes_session_id",
    ):
        op.drop_index(name, table_name="user_notes")
    op.drop_table("user_notes")
    op.drop_index("ix_fault_guidance_fmi", table_name="fault_guidance")
    op.drop_index("ix_fault_guidance_spn", table_name="fault_guidance")
    op.drop_table("fault_guidance")
    op.drop_index("ix_spn_definitions_spn", table_name="spn_definitions")
    op.drop_table("spn_definitions")
    op.drop_table("fmi_definitions")
