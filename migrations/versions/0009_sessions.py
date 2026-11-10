"""Vehicles, technicians, diagnostic sessions, workflow steps, test plans/steps, measurements, repairs (stage 08).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-10
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "technicians",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "vehicles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vin", sa.String(32), nullable=True),
        sa.Column("make", sa.String(80), nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("model_year", sa.Integer(), nullable=True),
        sa.Column("engine", sa.String(120), nullable=False),
        sa.Column("gearbox", sa.String(120), nullable=False),
        sa.Column("brake_system", sa.String(120), nullable=False),
        sa.Column("registration", sa.String(32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_vehicles_vin", "vehicles", ["vin"])
    op.create_table(
        "diagnostic_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id"), nullable=False),
        sa.Column("technician_id", sa.Integer(), sa.ForeignKey("technicians.id"), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("customer_name", sa.String(120), nullable=False),
        sa.Column("customer_phone", sa.String(40), nullable=False),
        sa.Column("complaint", sa.Text(), nullable=False),
        sa.Column("warning_lamps_reported", sa.Text(), nullable=False),
        sa.Column("driving_conditions", sa.Text(), nullable=False),
        sa.Column("fault_frequency", sa.String(16), nullable=False),
        sa.Column("environmental_conditions", sa.Text(), nullable=False),
        sa.Column("odometer_km", sa.Integer(), nullable=True),
        sa.Column("engine_hours", sa.Float(), nullable=True),
        sa.Column("is_training", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("original_snapshot_id", sa.Integer(), nullable=True),
        sa.Column("post_repair_snapshot_id", sa.Integer(), nullable=True),
    )
    op.create_index("ix_diagnostic_sessions_vehicle_id", "diagnostic_sessions", ["vehicle_id"])
    op.create_index("ix_diagnostic_sessions_started_at", "diagnostic_sessions", ["started_at"])
    op.create_table(
        "workflow_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False),
        sa.Column("step_key", sa.String(40), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("technician_id", sa.Integer(), nullable=True),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("done_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_workflow_steps_session_id", "workflow_steps", ["session_id"])
    op.create_table(
        "test_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
    )
    op.create_index("ix_test_plans_session_id", "test_plans", ["session_id"])
    op.create_table(
        "test_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("test_plan_id", sa.Integer(), sa.ForeignKey("test_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("expected_result", sa.Text(), nullable=False),
        sa.Column("actual_result", sa.Text(), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("source_spn", sa.Integer(), nullable=True),
        sa.Column("source_fmi", sa.Integer(), nullable=True),
    )
    op.create_index("ix_test_steps_test_plan_id", "test_steps", ["test_plan_id"])
    op.create_table(
        "measurements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False),
        sa.Column("test_step_id", sa.Integer(), sa.ForeignKey("test_steps.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(24), nullable=False),
        sa.Column("expected_min", sa.Float(), nullable=True),
        sa.Column("expected_max", sa.Float(), nullable=True),
        sa.Column("method", sa.String(80), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_measurements_session_id", "measurements", ["session_id"])
    op.create_table(
        "repairs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False),
        sa.Column("work_performed", sa.Text(), nullable=False),
        sa.Column("parts", sa.JSON(), nullable=False),
        sa.Column("technician_id", sa.Integer(), nullable=True),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_repairs_session_id", "repairs", ["session_id"])


def downgrade() -> None:
    for table in ("repairs", "measurements", "test_steps", "test_plans", "workflow_steps", "diagnostic_sessions",
                  "vehicles", "technicians"):
        op.drop_table(table)
