"""Connection manager: opens an interface, runs the listener, records raw logs, audits everything.

Stage 02: each connection also runs the ``J1939Parser`` (layer 5) and passive ``EcuDiscovery`` on top of the
listener. Nothing is sent (listen-only, D9).

Stage 03: a connection can carry its physical set-up (connector, adapter cable, termination, saved profile).
The cable is validated for the chosen channel; with the simulator, the cable's wiring and the simulated truck
state (``simulation``) decide what the interface sees (crossed lines: errors only, open circuit: silence).

Keeps the GUI thin: the Connection & Connector page and the "Connect to Truck" wizard only call this service.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from app.communication.can_frame_listener import CanFrameListener, ListenerEvent
from app.communication.connectors.cable import AdapterCable
from app.communication.connectors.model import DiagnosticConnector
from app.communication.connectors.simulated_connection import SimulatedConnectionState, Wiring, wiring_from_report
from app.communication.connectors.validation import CableReport, validate_cable
from app.communication.interface import DEFAULT_CHANNEL, BusState, HardwareInterface, InterfaceError
from app.communication.raw_logger import RawCanLogger
from app.communication.registry import InterfaceRegistry, default_registry
from app.communication.adapters.base import PythonCanInterface
from app.communication.detect import Detector
from app.communication.simulated import SimulatedInterface
from app.communication.transmit_guard import TransmitGuard
from app.models.can_log import CanLog
from app.protocols.j1939.parser import J1939Parser
from app.protocols.j1939.signals import SignalCatalog
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database
from app.services.ecu_discovery import EcuDiscovery
from app.services.live_decoder import LiveDecoder

if TYPE_CHECKING:
    from app.simulation.runner import ScenarioRunner

log = logging.getLogger(__name__)

#: Owner decision 2026-11-10: on a real truck, only adapters that enforce listen-only **in hardware** may be
#: used (PCAN, Kvaser, Vector). Adapters that cannot (CANable slcan / candleLight, SocketCAN) are refused, even
#: though the transmit guard would still block every frame: two independent protections, never one.
REQUIRE_HARDWARE_LISTEN_ONLY = True

CAN_LOG_DIR = "can_logs"


class ConnectionStateError(RuntimeError):
    """Operation not possible in the current connection state."""


@dataclass(frozen=True)
class ConnectionSetup:
    """Physical set-up of a connection (stage 03)."""

    connector: DiagnosticConnector
    cable: AdapterCable
    termination: bool = False
    profile_id: int | None = None
    oem_pin_acknowledged: bool = False

    def report(self, channel: str, interface: HardwareInterface) -> CableReport:
        return validate_cable(
            self.cable, self.connector, channel, interface_accepts_24v=interface.capabilities.accepts_24v_supply
        )

    def with_oem_pin_acknowledgement(self) -> ConnectionSetup:
        """Return immutable proof that the visible OEM-pin warning was acknowledged."""
        return ConnectionSetup(
            self.connector,
            self.cable,
            self.termination,
            self.profile_id,
            oem_pin_acknowledged=True,
        )


@dataclass(frozen=True)
class ConnectionInfo:
    connection_id: str
    interface_key: str
    interface_name: str
    bitrate: int
    channel: str
    is_simulation: bool
    connected_at: datetime
    device: str | None = None  # stage 07: real adapter channel, e.g. "PCAN_USBBUS1"


@dataclass(frozen=True)
class RecordingResult:
    can_log_id: int
    path: Path
    frame_count: int


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class ConnectionManager:
    def __init__(
        self,
        audit: AuditService,
        db: Database,
        data_dir: Path,
        registry: InterfaceRegistry | None = None,
        listener_options: dict | None = None,
    ) -> None:
        self.audit = audit
        self.db = db
        self.data_dir = data_dir
        self.registry = registry or default_registry()
        self.detector = Detector()  # stage 07: real adapters (drivers, plugged-in devices)
        self.guard = TransmitGuard(audit)
        self._listener_options = listener_options or {}
        self._lock = threading.RLock()
        self.interface: HardwareInterface | None = None
        self.listener: CanFrameListener | None = None
        self.info: ConnectionInfo | None = None
        self.parser: J1939Parser | None = None
        self.discovery: EcuDiscovery | None = None
        #: Stage 06: live values decoded from the J1939 messages of this connection.
        self.live: LiveDecoder | None = None
        self.signal_catalog: SignalCatalog | None = None  # None: the hand-written seed table
        self.stale_timeout_s = 3.0  # Settings → "Stale value timeout"
        self._recorder: RawCanLogger | None = None
        self._recording_id: int | None = None
        self.setup: ConnectionSetup | None = None
        self.cable_report: CableReport | None = None
        #: Simulated truck (bitrate, ignition, voltage, faults ...) for simulator connections; None = defaults.
        self.simulation: SimulatedConnectionState | None = None
        #: Training scenario attached to simulator connections (stage 05); never used with a real adapter.
        self.scenario: ScenarioRunner | None = None

    @property
    def is_connected(self) -> bool:
        return self.info is not None

    @property
    def is_recording(self) -> bool:
        return self._recorder is not None

    @property
    def can_log_id(self) -> int | None:
        """Database id of the raw CAN log being recorded (stage 06 links live recordings to it)."""
        return self._recording_id

    def create_interface(
        self, interface_key: str, channel: str, setup: ConnectionSetup | None = None, device: str | None = None
    ) -> tuple[HardwareInterface, CableReport | None]:
        """A new, not yet connected interface, prepared for ``setup`` (also used by bitrate auto-detect)."""
        interface = self.registry.get(interface_key).factory()
        if isinstance(interface, PythonCanInterface):
            interface.device = device or self._first_device(interface_key)
        report = setup.report(channel, interface) if setup is not None else None
        if isinstance(interface, SimulatedInterface):
            state = self.simulation or interface.connection
            if report is not None and state.wiring is Wiring.CORRECT:
                state = state.with_changes(wiring=wiring_from_report(report))
            interface.set_connection_state(state)
            interface.set_scenario(self.scenario)
        return interface, report

    def _first_device(self, interface_key: str) -> str:
        status = self.detector.status(interface_key)
        if not status.devices:
            reason = status.reason.value if status.reason else "no_device"
            raise InterfaceError(f"No {interface_key} device available ({reason}{': ' + status.detail if status.detail else ''})")
        return status.devices[0].device

    def require_oem_pin_acknowledgement(
        self,
        setup: ConnectionSetup | None,
        report: CableReport | None,
        *,
        operation: str,
        interface_key: str,
        channel: str,
        bitrate: int | None = None,
    ) -> None:
        """Enforce OEM-pin acknowledgement at the service boundary before bus access."""
        if report is None or not report.requires_acknowledgement:
            return
        if setup is not None and setup.oem_pin_acknowledged:
            return
        details = {
            "interface": interface_key,
            "channel": channel,
            "operation": operation,
            "error": "oem_pin_acknowledgement_required",
            "cable_findings": [finding.code for finding in report.findings],
        }
        if bitrate is not None:
            details["bitrate"] = bitrate
        self.audit.record(AuditCategory.SAFETY, f"{operation}_refused", details)
        raise ConnectionStateError("OEM pin verification acknowledgement required")

    def connect(
        self,
        interface_key: str,
        bitrate: int,
        channel: str = DEFAULT_CHANNEL,
        start_thread: bool = True,
        setup: ConnectionSetup | None = None,
        device: str | None = None,
    ):
        with self._lock:
            if self.is_connected:
                raise ConnectionStateError("Already connected; disconnect first")
            try:
                interface, report = self.create_interface(interface_key, channel, setup, device)
            except InterfaceError as exc:
                self.audit.record(AuditCategory.CONNECTION, "connect_failed",
                                  {"interface": interface_key, "device": device, "error": str(exc)})
                raise
            if report is not None and (not report.valid or report.has_danger):
                finding_codes = [finding.code for finding in report.findings]
                self.audit.record(
                    AuditCategory.CONNECTION,
                    "connect_failed",
                    {
                        "interface": interface_key,
                        "bitrate": bitrate,
                        "channel": channel,
                        "error": "unsafe_cable_mapping",
                        "cable_findings": finding_codes,
                    },
                )
                raise ConnectionStateError(
                    f"Unsafe cable mapping; connection refused ({', '.join(finding_codes)})"
                )
            if REQUIRE_HARDWARE_LISTEN_ONLY and not interface.is_simulation \
                    and not interface.capabilities.supports_listen_only:
                self.audit.record(AuditCategory.SAFETY, "connect_refused_no_hardware_listen_only",
                                  {"interface": interface_key, "device": getattr(interface, "device", device)})
                raise InterfaceError(
                    f"{interface.name} cannot enforce listen-only in hardware: refused on real vehicles"
                )
            self.require_oem_pin_acknowledgement(
                setup,
                report,
                operation="connect",
                interface_key=interface_key,
                channel=channel,
                bitrate=bitrate,
            )
            try:
                if setup is not None:
                    interface.set_termination(setup.termination)
                interface.connect(bitrate, channel)
            except InterfaceError as exc:
                self.audit.record(
                    AuditCategory.CONNECTION,
                    "connect_failed",
                    {"interface": interface_key, "bitrate": bitrate, "channel": channel, "error": str(exc)},
                )
                raise
            self.guard.reset()
            self.interface = interface
            self.setup, self.cable_report = setup, report
            self.listener = CanFrameListener(interface, on_event=self._on_listener_event, **self._listener_options)
            self.info = ConnectionInfo(
                connection_id=str(uuid.uuid4()),
                interface_key=interface_key,
                interface_name=interface.name,
                bitrate=bitrate,
                channel=channel,
                is_simulation=interface.is_simulation,
                connected_at=_utc_now(),
                device=getattr(interface, "device", None),
            )
            self.audit.record(
                AuditCategory.CONNECTION,
                "connected",
                {
                    "interface": interface_key,
                    "connection_id": self.info.connection_id,
                    "interface_name": interface.name,
                    "device": getattr(interface, "device", None),
                    "bitrate": bitrate,
                    "channel": channel,
                    "simulation": interface.is_simulation,
                    "listen_only_hardware": interface.capabilities.supports_listen_only,
                    "transmit_level": self.guard.level.value,
                    **self._setup_details(),
                    "scenario": self.scenario.scenario.scenario_id if interface.is_simulation and self.scenario else None,
                },
            )
            self.parser = J1939Parser(self.listener)
            self.discovery = EcuDiscovery(self.parser, self.audit, self.db)
            if self.signal_catalog is None:
                self.signal_catalog = SignalCatalog.from_seed()
            self.live = LiveDecoder(self.parser, self.signal_catalog, lambda: self.stale_timeout_s)
            if start_thread:
                self.listener.start()
            return self.info

    def disconnect(self) -> None:
        with self._lock:
            if not self.is_connected:
                return
            if self.is_recording:
                self.stop_recording()
            assert self.listener is not None and self.interface is not None and self.info is not None
            self.listener.stop()
            if self.discovery is not None:
                self.discovery.close()
            if self.live is not None:
                self.live.close()
            if self.parser is not None:
                self.parser.close()
            stats = self.listener.statistics()
            self.interface.disconnect()
            self.guard.reset()
            self.audit.record(
                AuditCategory.CONNECTION,
                "disconnected",
                {
                    "interface": self.info.interface_key,
                    "connection_id": self.info.connection_id,
                    "frames": stats.total_frames,
                    "error_frames": stats.error_frames,
                },
            )
            self.interface = self.listener = self.info = None
            self.parser = self.discovery = None
            self.live = None
            self.setup = self.cable_report = None

    def _setup_details(self) -> dict:
        if self.setup is None:
            return {}
        report = self.cable_report
        return {
            "connector_id": self.setup.connector.connector_id,
            "cable_id": self.setup.cable.cable_id,
            "profile_id": self.setup.profile_id,
            "termination": self.setup.termination,
            "oem_pin_acknowledged": self.setup.oem_pin_acknowledged,
            "cable_valid": report.valid if report else None,
            "cable_findings": [f.code for f in report.findings] if report else [],
        }

    def change_bitrate(self, bitrate: int) -> ConnectionInfo:
        with self._lock:
            if self.info is None:
                raise ConnectionStateError("Not connected")
            old, setup = self.info, self.setup
            self.audit.record(
                AuditCategory.CONNECTION,
                "bitrate_changed",
                {"interface": old.interface_key, "old": old.bitrate, "new": bitrate},
            )
            self.disconnect()
            return self.connect(old.interface_key, bitrate, old.channel, setup=setup, device=old.device)

    def change_channel(self, channel: str) -> ConnectionInfo:
        with self._lock:
            if self.info is None:
                raise ConnectionStateError("Not connected")
            old, setup = self.info, self.setup
            self.audit.record(
                AuditCategory.CONNECTION,
                "channel_changed",
                {"interface": old.interface_key, "old": old.channel, "new": channel},
            )
            self.disconnect()
            return self.connect(old.interface_key, old.bitrate, channel, setup=setup, device=old.device)

    def _on_listener_event(self, event: ListenerEvent) -> None:
        self.audit.record(AuditCategory.CONNECTION, f"bus_{event.kind}", dict(event.details))
        if event.kind == "bus_state_changed":
            self.guard.on_bus_state(BusState(event.details["new"]))

    # --- raw CAN recording ---

    def start_recording(self, session_id: int | None = None) -> Path:
        with self._lock:
            if self.info is None or self.listener is None:
                raise ConnectionStateError("Connect before recording")
            if self.is_recording:
                raise ConnectionStateError("Already recording")
            started = _utc_now()
            name = f"{started:%Y%m%d-%H%M%S}-{self.info.interface_key}.blf"
            path = self.data_dir / CAN_LOG_DIR / name
            recorder = RawCanLogger(path)
            with self.db.session() as session:
                row = CanLog(
                    session_id=session_id,
                    interface=self.info.interface_key,
                    channel=self.info.channel,
                    bitrate=self.info.bitrate,
                    started_at=started,
                    file_path=str(path),
                    frame_count=0,
                    connection_profile_id=self.setup.profile_id if self.setup else None,
                )
                session.add(row)
                session.flush()
                self._recording_id = row.id
            self._recorder = recorder
            self.listener.subscribe(recorder.write)
            self.audit.record(AuditCategory.USER_ACTION, "recording_started", {"file": str(path)}, session_id)
            return path

    def stop_recording(self) -> RecordingResult:
        with self._lock:
            if self._recorder is None or self._recording_id is None:
                raise ConnectionStateError("Not recording")
            recorder, can_log_id = self._recorder, self._recording_id
            if self.listener is not None:
                self.listener.unsubscribe(recorder.write)
            count = recorder.close()
            with self.db.session() as session:
                row = session.get(CanLog, can_log_id)
                assert row is not None
                row.ended_at = _utc_now()
                row.frame_count = count
                session_id = row.session_id
            self._recorder = self._recording_id = None
            self.audit.record(
                AuditCategory.USER_ACTION,
                "recording_stopped",
                {"file": str(recorder.path), "frames": count},
                session_id,
            )
            return RecordingResult(can_log_id, recorder.path, count)
