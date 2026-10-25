"""Connection manager: opens an interface, runs the listener, records raw logs, audits everything.

Stage 02: each connection also runs the ``J1939Parser`` (layer 5) and passive ``EcuDiscovery`` on top of the
listener. Nothing is sent (listen-only, D9).

Keeps the GUI thin: the Connection tab (and later the stage-03 wizard) only call this service.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.communication.can_frame_listener import CanFrameListener, ListenerEvent
from app.communication.interface import DEFAULT_CHANNEL, HardwareInterface, InterfaceError
from app.communication.raw_logger import RawCanLogger
from app.communication.registry import InterfaceRegistry, default_registry
from app.communication.transmit_guard import TransmitGuard
from app.communication.interface import BusState
from app.models.can_log import CanLog
from app.protocols.j1939.parser import J1939Parser
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database
from app.services.ecu_discovery import EcuDiscovery

log = logging.getLogger(__name__)

CAN_LOG_DIR = "can_logs"


class ConnectionStateError(RuntimeError):
    """Operation not possible in the current connection state."""


@dataclass(frozen=True)
class ConnectionInfo:
    interface_key: str
    interface_name: str
    bitrate: int
    channel: str
    is_simulation: bool
    connected_at: datetime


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
        self.guard = TransmitGuard(audit)
        self._listener_options = listener_options or {}
        self._lock = threading.RLock()
        self.interface: HardwareInterface | None = None
        self.listener: CanFrameListener | None = None
        self.info: ConnectionInfo | None = None
        self.parser: J1939Parser | None = None
        self.discovery: EcuDiscovery | None = None
        self._recorder: RawCanLogger | None = None
        self._recording_id: int | None = None

    @property
    def is_connected(self) -> bool:
        return self.info is not None

    @property
    def is_recording(self) -> bool:
        return self._recorder is not None

    def connect(self, interface_key: str, bitrate: int, channel: str = DEFAULT_CHANNEL, start_thread: bool = True):
        with self._lock:
            if self.is_connected:
                raise ConnectionStateError("Already connected; disconnect first")
            interface_type = self.registry.get(interface_key)
            interface = interface_type.factory()
            try:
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
            self.listener = CanFrameListener(interface, on_event=self._on_listener_event, **self._listener_options)
            self.info = ConnectionInfo(
                interface_key=interface_key,
                interface_name=interface.name,
                bitrate=bitrate,
                channel=channel,
                is_simulation=interface.is_simulation,
                connected_at=_utc_now(),
            )
            self.audit.record(
                AuditCategory.CONNECTION,
                "connected",
                {
                    "interface": interface_key,
                    "interface_name": interface.name,
                    "bitrate": bitrate,
                    "channel": channel,
                    "simulation": interface.is_simulation,
                    "listen_only_hardware": interface.capabilities.supports_listen_only,
                    "transmit_level": self.guard.level.value,
                },
            )
            self.parser = J1939Parser(self.listener)
            self.discovery = EcuDiscovery(self.parser, self.audit, self.db)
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
                    "frames": stats.total_frames,
                    "error_frames": stats.error_frames,
                },
            )
            self.interface = self.listener = self.info = None
            self.parser = self.discovery = None

    def change_bitrate(self, bitrate: int) -> ConnectionInfo:
        with self._lock:
            if self.info is None:
                raise ConnectionStateError("Not connected")
            old = self.info
            self.audit.record(
                AuditCategory.CONNECTION,
                "bitrate_changed",
                {"interface": old.interface_key, "old": old.bitrate, "new": bitrate},
            )
            self.disconnect()
            return self.connect(old.interface_key, bitrate, old.channel)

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
