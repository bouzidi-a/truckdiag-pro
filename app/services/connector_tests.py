"""Connector and connection tests (stage 03). All of them are **passive**: they only listen.

- Bus verdict: silent / active / overloaded / error-prone, from what was received.
- CAN presence test: listen for a fixed time (10 s by default) and count frames, frames/s, unique CAN IDs and
  unique J1939 source addresses; when nothing valid arrives, an ordered list of likely causes and what to check.
- Connection checks (wizard step 7): interface present, bus status, traffic, Address Claimed seen, ECUs listed,
  DM1 seen, verdict.
- CAN High/Low verification: the six confirmation steps, recorded.
- Battery-voltage check from the interface measurement (owner decision D19 thresholds; never a substitute for a
  multimeter at the batteries).
- Bitrate auto-detect: listen-only at each bitrate in turn, only on interfaces with hardware listen-only mode.

Every start and result is audited and stored in ``connection_tests``.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.communication.frame import CanFrame
from app.core.config import VoltageThresholds
from app.communication.interface import BusState, HardwareInterface, InterfaceError
from app.services.audit import AuditCategory, AuditService
from app.services.connection import ConnectionManager, ConnectionSetup, ConnectionStateError
from app.services.connection_profiles import record_connection_test

PRESENCE_TEST_DURATION_S = 10.0
CONNECTION_CHECK_DURATION_S = 4.0
AUTODETECT_LISTEN_S = 1.0
AUTODETECT_ORDER = (250_000, 500_000, 125_000, 1_000_000)
OVERLOAD_PERCENT = 80.0
ERROR_RATIO_LIMIT = 0.05  # more than 5 % error frames: error-prone
NO_SOURCE_ADDRESS = 0xFE


class BusVerdict(StrEnum):
    SILENT = "silent"
    ACTIVE = "active"
    OVERLOADED = "overloaded"
    ERROR_PRONE = "error_prone"


class Cause(StrEnum):
    """Likely causes when the bus does not answer, each with a ``guidance.<cause>`` text in the language files."""

    WRONG_CONNECTOR = "wrong_connector"
    WRONG_CHANNEL = "wrong_channel"
    WRONG_BITRATE = "wrong_bitrate"
    IGNITION_OFF = "ignition_off"
    SWAPPED_LINES = "swapped_lines"
    DAMAGED_CABLE = "damaged_cable"
    BAD_PINS = "bad_pins"
    BUS_FAULT = "bus_fault"
    INTERFACE_INCOMPATIBLE = "interface_incompatible"


_SILENT_ORDER = (
    Cause.IGNITION_OFF,
    Cause.WRONG_CONNECTOR,
    Cause.WRONG_CHANNEL,
    Cause.DAMAGED_CABLE,
    Cause.BAD_PINS,
    Cause.WRONG_BITRATE,
    Cause.BUS_FAULT,
    Cause.INTERFACE_INCOMPATIBLE,
)
_ERRORS_ONLY_ORDER = (
    Cause.WRONG_BITRATE,
    Cause.SWAPPED_LINES,
    Cause.DAMAGED_CABLE,
    Cause.BAD_PINS,
    Cause.BUS_FAULT,
    Cause.INTERFACE_INCOMPATIBLE,
    Cause.WRONG_CHANNEL,
    Cause.WRONG_CONNECTOR,
)
_SOME_ERRORS_ORDER = (Cause.BUS_FAULT, Cause.BAD_PINS, Cause.DAMAGED_CABLE, Cause.INTERFACE_INCOMPATIBLE)


@dataclass(frozen=True)
class PresenceStats:
    duration_s: float
    total_frames: int  # valid frames
    error_frames: int
    unique_ids: int
    unique_source_addresses: int
    source_addresses: tuple[int, ...]

    @property
    def frames_per_second(self) -> float:
        return self.total_frames / self.duration_s if self.duration_s > 0 else 0.0


def summarize_frames(frames: Iterable[CanFrame], duration_s: float) -> PresenceStats:
    """Statistics of a passive listening window (pure function)."""
    valid = errors = 0
    ids: set[tuple[int, bool]] = set()
    sources: set[int] = set()
    for frame in frames:
        if frame.is_error_frame:
            errors += 1
            continue
        valid += 1
        ids.add((frame.arbitration_id, frame.is_extended))
        if frame.is_extended and (frame.arbitration_id & 0xFF) != NO_SOURCE_ADDRESS:
            sources.add(frame.arbitration_id & 0xFF)
    return PresenceStats(duration_s, valid, errors, len(ids), len(sources), tuple(sorted(sources)))


def classify_bus(
    stats: PresenceStats,
    bus_state: BusState = BusState.ACTIVE,
    bus_load_percent: float = 0.0,
    overload_percent: float = OVERLOAD_PERCENT,
) -> BusVerdict:
    if bus_state in (BusState.PASSIVE, BusState.BUS_OFF):
        return BusVerdict.ERROR_PRONE
    if stats.total_frames == 0 and stats.error_frames == 0:
        return BusVerdict.SILENT
    if stats.error_frames > ERROR_RATIO_LIMIT * (stats.total_frames + stats.error_frames):
        return BusVerdict.ERROR_PRONE
    if bus_load_percent > overload_percent:
        return BusVerdict.OVERLOADED
    return BusVerdict.ACTIVE


def likely_causes(stats: PresenceStats, verdict: BusVerdict) -> list[Cause]:
    """Ordered guidance: the most likely cause first."""
    if verdict is BusVerdict.SILENT:
        return list(_SILENT_ORDER)
    if verdict is BusVerdict.ERROR_PRONE:
        return list(_ERRORS_ONLY_ORDER if stats.total_frames == 0 else _SOME_ERRORS_ORDER)
    return []


@dataclass(frozen=True)
class PresenceResult:
    stats: PresenceStats
    verdict: BusVerdict
    causes: tuple[Cause, ...]
    bus_state: BusState

    @property
    def passed(self) -> bool:
        return self.verdict in (BusVerdict.ACTIVE, BusVerdict.OVERLOADED)


class _ListeningWindow:
    """Collects the frames the listener receives between ``start`` and ``finish`` (listener thread → list)."""

    def __init__(self, manager: ConnectionManager, duration_s: float, clock: Callable[[], float]) -> None:
        self.manager = manager
        self.duration_s = duration_s
        self._clock = clock
        self._frames: list[CanFrame] = []
        self._lock = threading.Lock()
        self._started: float | None = None

    def _on_frame(self, frame: CanFrame) -> None:
        with self._lock:
            self._frames.append(frame)

    def start(self) -> None:
        if self.manager.listener is None:
            raise ConnectionStateError("Connect before running a connection test")
        self._started = self._clock()
        self.manager.listener.subscribe(self._on_frame)

    @property
    def elapsed(self) -> float:
        return 0.0 if self._started is None else self._clock() - self._started

    @property
    def progress(self) -> float:
        return min(1.0, self.elapsed / self.duration_s) if self.duration_s > 0 else 1.0

    @property
    def done(self) -> bool:
        return self.elapsed >= self.duration_s

    def _stop(self) -> tuple[PresenceStats, BusState, float]:
        listener = self.manager.listener
        if listener is not None:
            listener.unsubscribe(self._on_frame)
        with self._lock:
            frames = list(self._frames)
        duration = max(self.elapsed, 1e-6)
        stats = summarize_frames(frames, duration)
        if listener is None or self.manager.interface is None:
            return stats, BusState.UNKNOWN, 0.0
        return stats, self.manager.interface.bus_state(), listener.statistics().bus_load_percent

    def _profile_id(self) -> int | None:
        return self.manager.setup.profile_id if self.manager.setup else None


def _stats_details(stats: PresenceStats) -> dict[str, Any]:
    return {
        "duration_s": round(stats.duration_s, 2),
        "frames": stats.total_frames,
        "error_frames": stats.error_frames,
        "frames_per_second": round(stats.frames_per_second, 1),
        "unique_ids": stats.unique_ids,
        "unique_source_addresses": stats.unique_source_addresses,
        "source_addresses": list(stats.source_addresses),
    }


class CanPresenceTest(_ListeningWindow):
    def __init__(
        self,
        manager: ConnectionManager,
        duration_s: float = PRESENCE_TEST_DURATION_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(manager, duration_s, clock)

    def start(self) -> None:
        super().start()
        self.manager.audit.record(AuditCategory.USER_ACTION, "presence_test_started", {"duration_s": self.duration_s})

    def finish(self) -> PresenceResult:
        stats, bus_state, load = self._stop()
        verdict = classify_bus(stats, bus_state, load)
        result = PresenceResult(stats, verdict, tuple(likely_causes(stats, verdict)), bus_state)
        details = {**_stats_details(stats), "verdict": verdict.value, "causes": [c.value for c in result.causes]}
        self.manager.audit.record(AuditCategory.CONNECTION, "presence_test_result", details)
        record_connection_test(self.manager.db, "can_presence", verdict.value, details, self._profile_id())
        return result


class CheckItem(StrEnum):
    INTERFACE_PRESENT = "interface_present"
    BUS_STATUS = "bus_status"
    TRAFFIC = "traffic"
    ADDRESS_CLAIM = "address_claim"
    ECUS_LISTED = "ecus_listed"
    DM1_SEEN = "dm1_seen"


class PathSegment(StrEnum):
    """Segments of the data-path diagram (Truck ECUs → … → PC application)."""

    ECUS = "ecus"
    BUS = "bus"
    CONNECTOR = "connector"
    CABLE = "cable"
    INTERFACE = "interface"
    APPLICATION = "application"


@dataclass(frozen=True)
class ConnectionCheckResult:
    checks: dict[CheckItem, bool]
    verdict: BusVerdict
    causes: tuple[Cause, ...]
    stats: PresenceStats
    ecu_count: int
    dm1_count: int  # active DTCs over all ECUs
    broken_segment: PathSegment | None

    @property
    def passed(self) -> bool:
        return all(self.checks.values())


def broken_segment_for(checks: dict[CheckItem, bool], verdict: BusVerdict) -> PathSegment | None:
    if not checks[CheckItem.INTERFACE_PRESENT]:
        return PathSegment.INTERFACE
    if verdict is BusVerdict.SILENT:
        return PathSegment.CONNECTOR
    if verdict is BusVerdict.ERROR_PRONE:
        return PathSegment.CABLE
    if not checks[CheckItem.ECUS_LISTED]:
        return PathSegment.ECUS
    return None


class ConnectionChecks(_ListeningWindow):
    """Wizard step 7: listen for a few seconds, then evaluate the connection."""

    def __init__(
        self,
        manager: ConnectionManager,
        duration_s: float = CONNECTION_CHECK_DURATION_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(manager, duration_s, clock)

    def start(self) -> None:
        super().start()
        self.manager.audit.record(AuditCategory.CONNECTION, "connection_checks_started", {"duration_s": self.duration_s})

    def finish(self) -> ConnectionCheckResult:
        stats, bus_state, load = self._stop()
        verdict = classify_bus(stats, bus_state, load)
        discovery = self.manager.discovery
        ecus = discovery.snapshot() if discovery is not None else []
        interface = self.manager.interface
        checks = {
            CheckItem.INTERFACE_PRESENT: interface is not None and interface.is_connected,
            CheckItem.BUS_STATUS: bus_state in (BusState.ACTIVE, BusState.WARNING) and verdict is not BusVerdict.ERROR_PRONE,
            CheckItem.TRAFFIC: stats.total_frames > 0,
            CheckItem.ADDRESS_CLAIM: any(e.name is not None for e in ecus),
            CheckItem.ECUS_LISTED: bool(ecus),
            CheckItem.DM1_SEEN: any(e.dm1 is not None for e in ecus),
        }
        dm1_count = sum(len(e.dm1.dtcs) for e in ecus if e.dm1 is not None)
        result = ConnectionCheckResult(
            checks,
            verdict,
            tuple(likely_causes(stats, verdict)),
            stats,
            len(ecus),
            dm1_count,
            broken_segment_for(checks, verdict),
        )
        details = {
            **_stats_details(stats),
            "checks": {k.value: v for k, v in checks.items()},
            "verdict": verdict.value,
            "ecus": len(ecus),
            "active_dtcs": dm1_count,
            "causes": [c.value for c in result.causes],
        }
        self.manager.audit.record(AuditCategory.CONNECTION, "connection_checks_result", details)
        record_connection_test(
            self.manager.db, "connection_checks", "passed" if result.passed else "failed", details, self._profile_id()
        )
        return result


# --- CAN High/Low verification (manual steps, recorded) ---

HIGH_LOW_STEPS = (
    "adapter_disconnected",
    "pinout_confirmed",
    "pin_c_to_can_high",
    "pin_d_to_can_low",
    "shield_ground_per_docs",
    "reconnect_listen_only",
)


def record_high_low_verification(
    manager: ConnectionManager, answers: dict[str, bool], profile_id: int | None = None
) -> bool:
    """Store the technician's answers to the six steps. True only if every step was confirmed."""
    unknown = set(answers) - set(HIGH_LOW_STEPS)
    if unknown:
        raise ValueError(f"Unknown steps: {sorted(unknown)}")
    steps = {step: bool(answers.get(step, False)) for step in HIGH_LOW_STEPS}
    passed = all(steps.values())
    details = {"steps": steps}
    manager.audit.record(AuditCategory.USER_ACTION, "can_high_low_verification", {**details, "passed": passed})
    record_connection_test(manager.db, "can_high_low", "passed" if passed else "incomplete", details, profile_id)
    return passed


# --- battery voltage (D19) ---


@dataclass(frozen=True)
class VoltageAssessment:
    latest: float | None
    minimum: float | None
    maximum: float | None
    codes: tuple[str, ...]  # voltage_critical / voltage_low / voltage_high / voltage_unstable


def assess_voltage(samples: Sequence[tuple[float, float]], thresholds: VoltageThresholds) -> VoltageAssessment:
    """``samples`` are (monotonic time, volts), oldest first."""
    if not samples:
        return VoltageAssessment(None, None, None, ())
    latest_time, latest = samples[-1]
    window = [v for t, v in samples if t >= latest_time - thresholds.unstable_window_s]
    codes = []
    if latest < thresholds.critical_below_v:
        codes.append("voltage_critical")
    elif latest < thresholds.warn_below_v:
        codes.append("voltage_low")
    if latest > thresholds.warn_above_v:
        codes.append("voltage_high")
    if max(window) - min(window) > thresholds.unstable_delta_v:
        codes.append("voltage_unstable")
    return VoltageAssessment(latest, min(window), max(window), tuple(codes))


class VoltageMonitor:
    """Reads the interface-measured battery voltage on its own thread (never in the GUI thread)."""

    def __init__(
        self,
        interface: HardwareInterface,
        thresholds: VoltageThresholds,
        interval_s: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not interface.capabilities.can_measure_voltage:
            raise InterfaceError(f"{interface.name} does not measure battery voltage")
        self._interface = interface
        self.thresholds = thresholds
        self._interval = interval_s
        self._clock = clock
        self._samples: deque[tuple[float, float]] = deque(maxlen=600)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def sample_once(self) -> float | None:
        value = self._interface.read_voltage()
        if value is not None:
            with self._lock:
                self._samples.append((self._clock(), value))
        return value

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.sample_once()
            except InterfaceError:
                pass  # link problems are reported by the CAN listener
            self._stop.wait(self._interval)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="voltage-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def samples(self) -> list[tuple[float, float]]:
        with self._lock:
            return list(self._samples)

    def assessment(self) -> VoltageAssessment:
        return assess_voltage(self.samples(), self.thresholds)


def record_voltage_check(manager: ConnectionManager, assessment: VoltageAssessment) -> None:
    details = {
        "latest_v": assessment.latest,
        "min_v": assessment.minimum,
        "max_v": assessment.maximum,
        "warnings": list(assessment.codes),
        "note": "interface measurement between pins A and B; not a substitute for a multimeter at the batteries",
    }
    manager.audit.record(AuditCategory.CONNECTION, "voltage_check_result", details)
    profile_id = manager.setup.profile_id if manager.setup else None
    result = "no_reading" if assessment.latest is None else ("warning" if assessment.codes else "ok")
    record_connection_test(manager.db, "battery_voltage", result, details, profile_id)


# --- bitrate auto-detect (passive) ---


class AutoDetectRefusedError(InterfaceError):
    """Auto-detect needs an interface with hardware listen-only mode."""


@dataclass(frozen=True)
class AutoDetectResult:
    bitrate: int | None
    tried: tuple[tuple[int, int, int], ...]  # (bitrate, valid frames, error frames)


def autodetect_bitrate(
    manager: ConnectionManager,
    interface_key: str,
    channel: str,
    setup: ConnectionSetup | None = None,
    listen_s: float = AUTODETECT_LISTEN_S,
    order: Sequence[int] = AUTODETECT_ORDER,
    cancel: threading.Event | None = None,
) -> AutoDetectResult:
    """Listen at each bitrate in turn; the first with valid frames and few errors wins. Never transmits.

    Refused (and audited) on interfaces without hardware listen-only mode: listening at a wrong bitrate in
    normal mode would put error frames on the truck's bus.
    """
    if manager.is_connected:
        raise ConnectionStateError("Disconnect before auto-detecting the bitrate")
    probe, report = manager.create_interface(interface_key, channel, setup)
    manager.require_oem_pin_acknowledgement(
        setup,
        report,
        operation="bitrate_autodetect",
        interface_key=interface_key,
        channel=channel,
    )
    if not probe.capabilities.supports_listen_only:
        manager.audit.record(
            AuditCategory.SAFETY, "bitrate_autodetect_refused", {"interface": interface_key, "reason": "no_listen_only"}
        )
        raise AutoDetectRefusedError(f"{probe.name} has no listen-only mode: auto-detect is disabled")
    manager.audit.record(
        AuditCategory.CONNECTION, "bitrate_autodetect_started", {"interface": interface_key, "channel": channel}
    )
    tried: list[tuple[int, int, int]] = []
    found: int | None = None
    for bitrate in order:
        if cancel is not None and cancel.is_set():
            break
        if bitrate not in probe.capabilities.bitrates:
            continue
        interface, _ = manager.create_interface(interface_key, channel, setup)
        interface.connect(bitrate, channel)
        valid = errors = 0
        try:
            end = time.monotonic() + listen_s
            while time.monotonic() < end:
                frame = interface.receive(0.05)
                if frame is None:
                    continue
                if frame.is_error_frame:
                    errors += 1
                else:
                    valid += 1
        finally:
            interface.disconnect()
        tried.append((bitrate, valid, errors))
        if valid > 0 and errors <= ERROR_RATIO_LIMIT * (valid + errors):
            found = bitrate
            break
    result = AutoDetectResult(found, tuple(tried))
    details = {"interface": interface_key, "channel": channel, "bitrate": found, "tried": [list(t) for t in tried]}
    manager.audit.record(AuditCategory.CONNECTION, "bitrate_autodetect_result", details)
    record_connection_test(
        manager.db, "bitrate_autodetect", "found" if found else "not_found", details,
        setup.profile_id if setup else None,
    )
    return result
