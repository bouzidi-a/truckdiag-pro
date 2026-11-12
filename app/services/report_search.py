"""Report search (stage 12): find saved reports by VIN, date range, technician, fault code (SPN/FMI) or a
full-text match on the complaint, notes and fault descriptions (SQLite FTS5)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, text

from app.models import Report
from app.services.db import Database
from app.services.report_service import ReportData, _report


def _escape_fts(term: str) -> str:
    """Quote a term so FTS5 treats it literally (double any embedded quotes)."""
    return '"' + term.replace('"', '""') + '"'


class ReportSearch:
    def __init__(self, db: Database) -> None:
        self._db = db

    def search(self, *, vin: str | None = None, date_from: datetime | None = None,
               date_to: datetime | None = None, technician: str | None = None, spn: int | None = None,
               fmi: int | None = None, text_query: str | None = None) -> list[ReportData]:
        fts_terms: list[str] = []
        if spn is not None:
            fts_terms.append(f"spn{spn}")
        if fmi is not None:
            fts_terms.append(f"fmi{fmi}")
        if text_query and text_query.strip():
            fts_terms.append(_escape_fts(text_query.strip()))

        with self._db.session() as session:
            matched_pks: set[int] | None = None
            if fts_terms:
                rows = session.execute(
                    text("SELECT report_pk FROM reports_fts WHERE reports_fts MATCH :q"),
                    {"q": " AND ".join(fts_terms)},
                ).all()
                matched_pks = {r[0] for r in rows}
                if not matched_pks:
                    return []

            query = select(Report).order_by(Report.created_at.desc(), Report.id.desc())
            if vin and vin.strip():
                query = query.where(Report.vin.like(f"%{vin.strip()}%"))
            if technician and technician.strip():
                query = query.where(Report.technician.like(f"%{technician.strip()}%"))
            if date_from is not None:
                query = query.where(Report.created_at >= date_from)
            if date_to is not None:
                query = query.where(Report.created_at <= date_to)
            if matched_pks is not None:
                query = query.where(Report.id.in_(matched_pks))
            return [_report(row) for row in session.scalars(query)]
