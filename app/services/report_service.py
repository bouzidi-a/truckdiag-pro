"""Report service (stage 12): generate a session PDF, store it with a DB record and file hash, and index it for
search. Regenerating a session's report creates a **new version** and never overwrites an earlier file; a report
can be marked finalized. Every generation is audited."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select, text

from app.models import Report
from app.reports.collector import ReportCollector
from app.reports.model import ConnectionInfo, LiveValue, Workshop
from app.reports.pdf_builder import build_pdf, report_texts
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database
from app.services.knowledge_base import KnowledgeBase
from app.services.scan_snapshots import ScanSnapshotService
from app.services.session_service import SessionService


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class ReportData:
    id: int
    report_id: str
    session_id: int
    version: int
    language: str
    technician: str
    vin: str
    file_path: str
    finalized: bool
    created_at: datetime


def _report(row: Report) -> ReportData:
    return ReportData(row.id, row.report_id, row.session_id, row.version, row.language, row.technician, row.vin,
                      row.file_path, row.finalized, row.created_at)


class ReportService:
    def __init__(self, db: Database, audit: AuditService, sessions: SessionService, knowledge: KnowledgeBase,
                 snapshots: ScanSnapshotService, data_dir: Path, clock: Callable[[], datetime] = _utc_now) -> None:
        self._db = db
        self._audit = audit
        self._sessions = sessions
        self._collector = ReportCollector(sessions, knowledge, snapshots)
        self._dir = Path(data_dir) / "reports"
        self._clock = clock

    def generate(self, session_id: int, language: str, *, workshop: Workshop | None = None,
                 connection: ConnectionInfo | None = None, live_values: Sequence[LiveValue] = (),
                 graph_images: Sequence[str] = ()) -> ReportData:
        if language not in ("en", "fr"):
            raise ValueError(f"Unsupported report language {language!r}")
        created = self._clock()
        version = self._next_version(session_id)
        report_id = f"{created:%Y%m%d}-{session_id}-v{version}"
        model = self._collector.collect(
            session_id, language, report_id=report_id, version=version, workshop=workshop or Workshop(),
            connection=connection, live_values=live_values, graph_images=graph_images, created_at=created)

        path = self._dir / f"{report_id}.pdf"
        build_pdf(model, path)
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()

        with self._db.session() as session:
            row = Report(session_id=session_id, report_id=report_id, version=version, language=language,
                         technician=model.technician_name, vin=model.vehicle.vin, file_path=str(path),
                         file_hash=file_hash, finalized=False, created_at=created)
            session.add(row)
            session.flush()
            report_pk = row.id
            faults_text = " ".join(f"spn{f.spn} fmi{f.fmi} {f.description}" for f in model.faults)
            notes_text = " ".join([*model.notes, *model.next_steps])
            session.execute(
                text("INSERT INTO reports_fts (report_pk, vin, complaint, notes, faults) "
                     "VALUES (:pk, :vin, :complaint, :notes, :faults)"),
                {"pk": report_pk, "vin": model.vehicle.vin, "complaint": model.complaint,
                 "notes": notes_text, "faults": faults_text},
            )
            result = _report(row)
        self._audit.record(AuditCategory.USER_ACTION, "report_generated",
                           {"session_id": session_id, "report_id": report_id, "version": version,
                            "language": language, "file_hash": file_hash}, session_id)
        return result

    def _next_version(self, session_id: int) -> int:
        with self._db.session() as session:
            count = session.scalar(select(func.count()).select_from(Report)
                                   .where(Report.session_id == session_id))
        return int(count or 0) + 1

    def finalize(self, report_id_pk: int) -> ReportData:
        with self._db.session() as session:
            row = session.get(Report, report_id_pk)
            if row is None:
                raise ValueError(f"Unknown report {report_id_pk}")
            row.finalized = True
            result = _report(row)
        self._audit.record(AuditCategory.USER_ACTION, "report_finalized",
                           {"report": result.report_id}, result.session_id)
        return result

    def reports(self, session_id: int | None = None) -> list[ReportData]:
        with self._db.session() as session:
            query = select(Report).order_by(Report.id.desc())
            if session_id is not None:
                query = query.where(Report.session_id == session_id)
            return [_report(row) for row in session.scalars(query)]

    def get(self, report_pk: int) -> ReportData | None:
        with self._db.session() as session:
            row = session.get(Report, report_pk)
            return _report(row) if row else None

    def validate_report_wording(self, session_id: int, language: str) -> list[str]:
        """The report's own prose, for the wording-safety test (no DB writes)."""
        model = self._collector.collect(session_id, language, report_id="preview", version=0, workshop=Workshop())
        return report_texts(model)
