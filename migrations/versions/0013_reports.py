"""Saved PDF reports and the full-text search table (stage 12).

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("diagnostic_sessions.id"), nullable=False, index=True),
        sa.Column("report_id", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("language", sa.String(4), nullable=False),
        sa.Column("technician", sa.String(120), nullable=False, server_default=""),
        sa.Column("vin", sa.String(32), nullable=False, server_default=""),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("finalized", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_reports_report_id", "reports", ["report_id"])
    op.create_index("ix_reports_vin", "reports", ["vin"])
    op.create_index("ix_reports_created_at", "reports", ["created_at"])
    # Full-text search over the report's text. Populated by ReportService; keyed by the reports.id (report_pk).
    op.execute(
        "CREATE VIRTUAL TABLE reports_fts USING fts5("
        "report_pk UNINDEXED, vin, complaint, notes, faults, tokenize='unicode61')"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reports_fts")
    op.drop_index("ix_reports_created_at", table_name="reports")
    op.drop_index("ix_reports_vin", table_name="reports")
    op.drop_index("ix_reports_report_id", table_name="reports")
    op.drop_table("reports")
