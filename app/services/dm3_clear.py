"""Simulator-only DM3 training workflow. Real interfaces remain structurally listen-only."""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from app.communication.interface import BusState
from app.communication.simulated import SimulatedInterface
from app.core.config import Language, VoltageThresholds
from app.services.audit import AuditCategory, AuditService
from app.services.connection import ConnectionManager
from app.services.scan_snapshots import ScanSnapshotService


class Dm3RefusedError(RuntimeError):
    """Raised when a DM3 safety prerequisite is not satisfied."""


CONFIRMATIONS = {Language.EN: "CLEAR PREVIOUS FAULTS", Language.FR: "EFFACER LES DEFAUTS PRECEDENTS"}


@dataclass(frozen=True)
class Dm3Token:
    value: str
    connection_id: str
    snapshot_id: int
    source_address: int


@dataclass(frozen=True)
class Dm3Outcome:
    source_address: int
    before: tuple[tuple[int, int, int, int], ...]
    after: tuple[tuple[int, int, int, int], ...]


class Dm3ClearService:
    def __init__(
        self,
        manager: ConnectionManager,
        snapshots: ScanSnapshotService,
        audit: AuditService,
        thresholds: VoltageThresholds,
    ) -> None:
        self._manager = manager
        self._snapshots = snapshots
        self._audit = audit
        self._thresholds = thresholds
        self._tokens: dict[str, Dm3Token] = {}

    def _refuse(self, reason: str, source_address: int | None = None) -> None:
        details = {"reason": reason}
        if source_address is not None:
            details["source_address"] = source_address
        self._audit.record(AuditCategory.SAFETY, "dm3_refused", details)
        raise Dm3RefusedError(reason)

    def issue_token(
        self,
        *,
        snapshot_id: int,
        source_address: int,
        language: Language | str,
        confirmation: str,
    ) -> Dm3Token:
        info = self._manager.info
        interface = self._manager.interface
        if info is None or interface is None or not interface.is_connected:
            self._refuse("not_connected", source_address)
        if not info.is_simulation or not isinstance(interface, SimulatedInterface):
            self._refuse("simulation_only", source_address)
        snapshot = self._snapshots.get(snapshot_id)
        if snapshot is None or snapshot.connection_id != info.connection_id:
            self._refuse("current_connection_snapshot_required", source_address)
        if not any(ecu.get("source_address") == source_address for ecu in snapshot.payload.get("ecus", [])):
            self._refuse("selected_ecu_not_in_snapshot", source_address)
        if interface.bus_state() is not BusState.ACTIVE:
            self._refuse("bus_not_active", source_address)
        voltage = interface.read_voltage()
        if voltage is None:
            self._refuse("voltage_unknown", source_address)
        if voltage < self._thresholds.critical_below_v:
            self._refuse("voltage_critical", source_address)
        try:
            expected = CONFIRMATIONS[Language(language)]
        except ValueError:
            self._refuse("unsupported_language", source_address)
        if confirmation != expected:
            self._refuse("confirmation_mismatch", source_address)
        token = Dm3Token(secrets.token_urlsafe(24), info.connection_id, snapshot_id, source_address)
        self._tokens[token.value] = token
        self._audit.record(
            AuditCategory.COMMAND,
            "dm3_token_issued",
            {"connection_id": info.connection_id, "snapshot_id": snapshot_id, "source_address": source_address},
        )
        return token

    def clear(self, token_value: str) -> Dm3Outcome:
        token = self._tokens.pop(token_value, None)
        if token is None:
            self._refuse("invalid_or_used_token")
        info = self._manager.info
        interface = self._manager.interface
        if info is None or interface is None or info.connection_id != token.connection_id:
            self._refuse("connection_changed", token.source_address)
        if not info.is_simulation or not isinstance(interface, SimulatedInterface) or interface.vehicle is None:
            self._refuse("simulation_only", token.source_address)
        if interface.bus_state() is not BusState.ACTIVE:
            self._refuse("bus_not_active", token.source_address)
        voltage = interface.read_voltage()
        if voltage is None or voltage < self._thresholds.critical_below_v:
            self._refuse("voltage_not_safe", token.source_address)
        try:
            before_dtcs, after_dtcs = interface.vehicle.clear_dm2(token.source_address)
        except KeyError:
            self._refuse("selected_ecu_not_found", token.source_address)
        convert = lambda values: tuple((item.spn, item.fmi, item.oc, item.cm) for item in values)
        outcome = Dm3Outcome(token.source_address, convert(before_dtcs), convert(after_dtcs))
        self._audit.record(
            AuditCategory.COMMAND,
            "dm3_simulated_clear_completed",
            {
                "connection_id": info.connection_id,
                "snapshot_id": token.snapshot_id,
                "source_address": token.source_address,
                "before": [list(item) for item in outcome.before],
                "after": [list(item) for item in outcome.after],
            },
        )
        return outcome
