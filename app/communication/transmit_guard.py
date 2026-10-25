"""Transmit guard: the single gate for anything that would send a frame to a bus.

Owner decision D9 (2026-10-21): **listen-only for now.** The guard has one level, LISTEN_ONLY, and refuses
every frame. Read requests and write commands (and the confirmation flow for them) will only be added after the
owner has discussed D9 again; until then no code path in the application can transmit.

Every refusal is written to the audit log (category ``safety``) and raises ``TransmitRefusedError``.
"""

from __future__ import annotations

import logging
from enum import StrEnum

from app.communication.frame import CanFrame
from app.communication.interface import BusState
from app.services.audit import AuditCategory, AuditService

log = logging.getLogger(__name__)


class TransmitLevel(StrEnum):
    LISTEN_ONLY = "listen_only"


class TransmitRefusedError(PermissionError):
    """Raised for every transmit attempt while the guard does not allow it."""


class TransmitGuard:
    def __init__(self, audit: AuditService) -> None:
        self._audit = audit
        self.level = TransmitLevel.LISTEN_ONLY

    def request_transmit(self, frame: CanFrame, reason: str) -> None:
        """Ask to send ``frame``. In listen-only mode this always refuses (and audits the attempt)."""
        self._audit.record(
            AuditCategory.SAFETY,
            "transmit_refused",
            {
                "level": self.level.value,
                "can_id": frame.id_text,
                "data": frame.data_text,
                "reason": reason,
            },
        )
        log.warning("Transmit refused (%s): %s %s", self.level, frame.id_text, reason)
        raise TransmitRefusedError("Listen-only: the application does not send anything to the vehicle")

    def reset(self) -> None:
        """Back to listen-only (called on every connect, disconnect and reconnect)."""
        self.level = TransmitLevel.LISTEN_ONLY

    def on_bus_state(self, state: BusState) -> None:
        """Error-passive or bus-off always forces listen-only (the only level today)."""
        if state in (BusState.PASSIVE, BusState.BUS_OFF):
            self.reset()
