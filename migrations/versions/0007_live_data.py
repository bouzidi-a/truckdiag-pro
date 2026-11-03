"""Live data: live_parameters, recordings, live_samples, recording_markers (stage 06).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_parameters",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("spn", sa.Integer(), nullable=True),
        sa.Column("pgn", sa.Integer(), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_fr", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False),
        sa.Column("valid_min", sa.Float(), nullable=True),
        sa.Column("valid_max", sa.Float(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("verification", sa.String(40), nullable=False),
    )
    op.create_index("ix_live_parameters_spn", "live_parameters", ["spn"])
    op.create_table(
        "recordings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("can_log_id", sa.Integer(), sa.ForeignKey("can_logs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("is_training", sa.Boolean(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
    )
    op.create_index("ix_recordings_session_id", "recordings", ["session_id"])
    op.create_index("ix_recordings_started_at", "recordings", ["started_at"])
    op.create_table(
        "live_samples",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("recording_id", sa.Integer(), sa.ForeignKey("recordings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ts", sa.Float(), nullable=False),
        sa.Column("sa", sa.Integer(), nullable=False),
        sa.Column("spn", sa.Integer(), nullable=True),
        sa.Column("signal", sa.String(80), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
    )
    op.create_index("ix_live_samples_recording_id_ts", "live_samples", ["recording_id", "ts"])
    op.create_index("ix_live_samples_spn", "live_samples", ["spn"])
    op.create_table(
        "recording_markers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("recording_id", sa.Integer(), sa.ForeignKey("recordings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ts", sa.Float(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
    )
    op.create_index("ix_recording_markers_recording_id", "recording_markers", ["recording_id"])


def downgrade() -> None:
    op.drop_index("ix_recording_markers_recording_id", table_name="recording_markers")
    op.drop_table("recording_markers")
    op.drop_index("ix_live_samples_spn", table_name="live_samples")
    op.drop_index("ix_live_samples_recording_id_ts", table_name="live_samples")
    op.drop_table("live_samples")
    op.drop_index("ix_recordings_started_at", table_name="recordings")
    op.drop_index("ix_recordings_session_id", table_name="recordings")
    op.drop_table("recordings")
    op.drop_index("ix_live_parameters_spn", table_name="live_parameters")
    op.drop_table("live_parameters")
