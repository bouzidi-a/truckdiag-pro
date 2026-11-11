"""Circuit Test Assistant service (stage 10).

Holds the circuit-template library, evaluates the readings a technician enters (``engine``), builds the cautious
summary (``summary``), and records the run in the current session: one test step ("Circuit test: <component>") plus
one measurement per reading in the session's test plan, and a ``circuit_tests`` row with the overall result. Every
action is audited with the session id. Mirrors ``ProfileService`` for template access and reload.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select

from app.assistants.circuit.engine import CircuitEvaluation, evaluate
from app.assistants.circuit.loader import CircuitTemplateLibrary, LoadedTemplate
from app.assistants.circuit.schema import CircuitTemplate
from app.assistants.circuit.summary import build_summary
from app.models import CircuitTest
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database
from app.services.session_service import SessionService


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class CircuitRunResult:
    circuit_test_id: int
    session_id: int
    template_key: str
    component: str
    summary: str
    result: str
    evaluation: CircuitEvaluation


@dataclass(frozen=True)
class CircuitTestData:
    id: int
    session_id: int
    template_key: str
    component: str
    summary: str
    result: str
    started_at: datetime
    finished_at: datetime | None


class CircuitServiceError(ValueError):
    """Invalid circuit-assistant operation (unknown template, no active session …)."""


class CircuitService:
    def __init__(self, db: Database, audit: AuditService, library: CircuitTemplateLibrary,
                 sessions: SessionService) -> None:
        self._db = db
        self._audit = audit
        self._sessions = sessions
        self.library = library

    # --- templates ---

    def reload(self) -> list[str]:
        self.library.reload()
        return list(self.library.errors)

    def templates(self) -> list[LoadedTemplate]:
        return self.library.all()

    def template(self, key: str) -> CircuitTemplate | None:
        loaded = self.library.get(key)
        return loaded.template if loaded else None

    def loaded(self, key: str) -> LoadedTemplate | None:
        return self.library.get(key)

    def templates_for_spn(self, spn: int) -> list[LoadedTemplate]:
        return self.library.for_spn(spn)

    # --- running a test ---

    def run(self, session_id: int, template_key: str, measured: Mapping[str, float | None], *,
            language: str = "en", component: str = "") -> CircuitRunResult:
        template = self.template(template_key)
        if template is None:
            raise CircuitServiceError(f"Unknown circuit template {template_key!r}")
        data = self._sessions.get_session(session_id)  # raises SessionError if unknown
        if not data.is_open:
            raise CircuitServiceError("This session is closed")

        started = _utc_now()
        evaluation = evaluate(template, measured)
        text = build_summary(template, evaluation, language)
        component = component or (template.component_fr if language == "fr" else template.component_en)

        description = (f"Test de circuit : {component}" if language == "fr" else f"Circuit test: {component}")
        test_step_id = self._sessions.add_test_step(
            session_id, description, expected_result=text, source_spn=template.related_spn)
        self._sessions.set_test_step_outcome(test_step_id, evaluation.result, actual_result=text)

        for step in evaluation.step_outcomes:
            name = step.name_fr if language == "fr" else step.name_en
            self._sessions.add_measurement(
                session_id, name, step.value, unit=step.unit, expected_min=step.expected_min,
                expected_max=step.expected_max, method=template.signal_kind.value, test_step_id=test_step_id)

        with self._db.session() as session:
            row = CircuitTest(session_id=session_id, test_step_id=test_step_id, template_key=template_key,
                              component=component, summary=text, result=evaluation.result,
                              started_at=started, finished_at=_utc_now())
            session.add(row)
            session.flush()
            circuit_test_id = row.id
        self._audit.record(AuditCategory.USER_ACTION, "circuit_test_recorded",
                           {"session_id": session_id, "circuit_test_id": circuit_test_id,
                            "template": template_key, "result": evaluation.result}, session_id)
        return CircuitRunResult(circuit_test_id, session_id, template_key, component, text, evaluation.result,
                                evaluation)

    def circuit_tests(self, session_id: int) -> list[CircuitTestData]:
        with self._db.session() as session:
            rows = session.scalars(
                select(CircuitTest).where(CircuitTest.session_id == session_id).order_by(CircuitTest.id)
            ).all()
            return [CircuitTestData(r.id, r.session_id, r.template_key, r.component, r.summary, r.result,
                                    r.started_at, r.finished_at) for r in rows]
