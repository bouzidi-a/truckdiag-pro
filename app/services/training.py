"""Learning mode (stage 05): start a training scenario on the simulator, record the trainee's answers.

Safety: a scenario is attached only to the simulator interface (``ConnectionManager.create_interface``). Starting
one is refused — and audited — while any adapter is connected, so it can never be combined with a real truck; the
trainee then connects to the simulator through the normal wizard (the scenario may begin with a connection
problem to find). Attempts are stored locally with ``is_training = True``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.models import TrainingAttempt
from app.services.audit import AuditCategory, AuditService
from app.services.connection import ConnectionManager
from app.services.db import Database
from app.simulation.runner import ScenarioRunner
from app.simulation.scenario import Scenario, load_scenarios


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class TrainingRefusedError(RuntimeError):
    """A training scenario cannot start in the current state."""


@dataclass(frozen=True)
class AttemptData:
    id: int
    scenario_id: str
    started_at: datetime
    finished_at: datetime | None
    answers: dict[str, Any]
    hints_shown: int


def _attempt(row: TrainingAttempt) -> AttemptData:
    return AttemptData(row.id, row.scenario_id, row.started_at, row.finished_at, dict(row.answers), row.hints_shown)


class TrainingService:
    def __init__(
        self,
        manager: ConnectionManager,
        db: Database,
        audit: AuditService,
        scenarios: list[Scenario] | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.manager = manager
        self._db = db
        self._audit = audit
        self._scenarios = {s.scenario_id: s for s in (scenarios if scenarios is not None else load_scenarios())}
        self._clock = clock
        self.runner: ScenarioRunner | None = None
        self.attempt_id: int | None = None

    def scenarios(self) -> list[Scenario]:
        return sorted(self._scenarios.values(), key=lambda s: s.scenario_id)

    def scenario(self, scenario_id: str) -> Scenario:
        return self._scenarios[scenario_id]

    @property
    def active(self) -> Scenario | None:
        return self.runner.scenario if self.runner else None

    def start(self, scenario_id: str, seed: int | None = None) -> ScenarioRunner:
        scenario = self._scenarios[scenario_id]
        info = self.manager.info
        if info is not None and not info.is_simulation:
            self._audit.record(AuditCategory.SAFETY, "training_refused",
                               {"scenario_id": scenario_id, "reason": "real_adapter_connected"})
            raise TrainingRefusedError("A real adapter is connected: training scenarios run on the simulator only")
        if info is not None:
            raise TrainingRefusedError("Disconnect the simulator first; the scenario starts at the next connection")
        runner = ScenarioRunner(scenario, seed)
        self.runner = runner
        self.manager.scenario = runner
        self.manager.simulation = scenario.connection.state(runner.engine.seed)
        with self._db.session() as session:
            row = TrainingAttempt(scenario_id=scenario_id, scenario_version=scenario.version,
                                  started_at=self._clock(), answers={}, hints_shown=0, is_training=True)
            session.add(row)
            session.flush()
            self.attempt_id = row.id
        self._audit.record(AuditCategory.USER_ACTION, "training_started",
                           {"scenario_id": scenario_id, "version": scenario.version, "seed": runner.engine.seed,
                            "attempt_id": self.attempt_id})
        return runner

    def record_hint(self) -> int:
        if self.attempt_id is None:
            return 0
        with self._db.session() as session:
            row = session.get(TrainingAttempt, self.attempt_id)
            assert row is not None
            row.hints_shown += 1
            shown = row.hints_shown
        self._audit.record(AuditCategory.USER_ACTION, "training_hint_shown", {"attempt_id": self.attempt_id,
                                                                              "hints_shown": shown})
        return shown

    def finish(self, found: str, next_tests: str) -> AttemptData:
        if self.attempt_id is None or self.runner is None:
            raise TrainingRefusedError("No training scenario is running")
        answers = {"found": found.strip(), "next_tests": next_tests.strip(),
                   "sim_time_s": round(self.runner.sim_time, 1)}
        with self._db.session() as session:
            row = session.get(TrainingAttempt, self.attempt_id)
            assert row is not None
            row.finished_at = self._clock()
            row.answers = answers
            data = _attempt(row)
        self._audit.record(AuditCategory.USER_ACTION, "training_finished",
                           {"attempt_id": data.id, "scenario_id": data.scenario_id, "answers": answers})
        return data

    def stop(self) -> None:
        """Detach the scenario: the next simulator connection is the default simulated truck again."""
        if self.runner is not None:
            self._audit.record(AuditCategory.USER_ACTION, "training_stopped",
                               {"scenario_id": self.runner.scenario.scenario_id, "attempt_id": self.attempt_id})
        self.runner = None
        self.attempt_id = None
        self.manager.scenario = None
        self.manager.simulation = None

    def attempts(self, scenario_id: str | None = None) -> list[AttemptData]:
        query = select(TrainingAttempt).order_by(TrainingAttempt.id.desc())
        if scenario_id is not None:
            query = query.where(TrainingAttempt.scenario_id == scenario_id)
        with self._db.session() as session:
            return [_attempt(row) for row in session.scalars(query)]
