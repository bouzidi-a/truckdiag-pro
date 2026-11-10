"""Guided diagnostic workflow (stage 08), strict order (owner decision 2026-11-10).

The steps run in a fixed order; only the current (first not-done) step can be completed, and some steps are
**gated** by a safety condition that must hold first:

* ``full_system_scan`` cannot be completed until the session's original (pre-repair) scan snapshot is saved —
  this is what later lets DM3 clear fault memory (CLAUDE.md: "fault memory cannot be cleared before the original
  scan is saved");
* ``post_repair_scan`` cannot be completed until the post-repair snapshot is saved.

This module is pure (no database): it decides, from a session's state, which step is current and whether a step
may be completed. ``SessionService`` persists the ``workflow_steps`` rows and the snapshots.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

# The order is the workshop sequence from spec §6. "report" only marks the session ready; the PDF is stage 12.
WORKFLOW_STEPS: tuple[str, ...] = (
    "pre_scan",
    "battery_voltage",
    "full_system_scan",
    "active_fault_review",
    "historical_fault_review",
    "live_data_capture",
    "fault_prioritization",
    "test_plan_creation",
    "measurement_recording",
    "repair_confirmation",
    "post_repair_scan",
    "road_test_validation",
    "report",
)

#: Steps that may not be marked done until a condition holds (checked by SessionService).
GATED_STEPS = {
    "full_system_scan": "original_scan_saved",
    "post_repair_scan": "post_repair_scan_saved",
}


class StepResult(StrEnum):
    OK = "ok"
    ISSUE_FOUND = "issue_found"
    NOT_APPLICABLE = "not_applicable"


class WorkflowError(RuntimeError):
    """A step was completed out of order, or before its safety gate was satisfied."""


@dataclass(frozen=True)
class StepState:
    key: str
    order_index: int
    status: str  # pending / done
    result: str
    notes: str

    @property
    def done(self) -> bool:
        return self.status == "done"


def current_step(steps: list[StepState]) -> str | None:
    """The first step not yet done (strict order), or None when the workflow is finished."""
    for step in sorted(steps, key=lambda s: s.order_index):
        if not step.done:
            return step.key
    return None


def is_complete(steps: list[StepState]) -> bool:
    return all(step.done for step in steps)


def check_can_complete(steps: list[StepState], step_key: str, gates_met: set[str]) -> None:
    """Raise WorkflowError unless ``step_key`` is the current step and its gate (if any) is satisfied."""
    if step_key not in WORKFLOW_STEPS:
        raise WorkflowError(f"Unknown workflow step {step_key!r}")
    expected = current_step(steps)
    if step_key != expected:
        raise WorkflowError(f"Strict workflow: do {expected!r} before {step_key!r}")
    gate = GATED_STEPS.get(step_key)
    if gate is not None and gate not in gates_met:
        raise WorkflowError(f"Step {step_key!r} is blocked until {gate!r}")
