"""ECU discovery (passive): which ECUs are on the bus, their NAME, identification and DM1/DM2 codes.

Listen-only (owner decision D9, 2026-10-25): discovery only *listens*. An ECU is listed as soon as any frame comes
from its source address; its NAME comes from overheard Address Claimed messages; identification strings and DM2
appear only if they are overheard (they are normally sent on request, which this stage does not do). The active
discovery planned for level 1 (global request for Address Claimed, per-ECU identification requests) is not built.

Storage and audit: each ECU gets an ``ecus`` row; every *change* of an ECU's DM1/DM2 content stores its DTCs in
``dtc_readings`` and writes a ``scan`` audit entry (a DM1 repeated every second with the same content is not
stored again). Database and audit writes run in order on a small writer thread, so neither the listener thread nor
the GUI ever waits for the disk.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.models import DtcReading, Ecu
from app.protocols.j1939.address_claim import AddressClaimTracker, ClaimOutcome
from app.protocols.j1939.constants import GLOBAL_ADDRESS, NULL_ADDRESS, PREFERRED_ADDRESSES, PreferredAddress
from app.protocols.j1939.dm import DM_TYPE_BY_PGN, DiagnosticMessage, DmType, decode_dm
from app.protocols.j1939.identification import decode_identification
from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.name import J1939Name
from app.protocols.j1939.parser import J1939Parser
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database

log = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class EcuInfo:
    source_address: int
    preferred: PreferredAddress | None
    name: J1939Name | None
    identification: dict[str, dict[str, str]]
    frames: int
    frames_per_second: float
    last_seen: float  # monotonic
    dm1: DiagnosticMessage | None
    dm2: DiagnosticMessage | None


@dataclass
class _EcuState:
    source_address: int
    row_id: int | None = None
    name: J1939Name | None = None
    identification: dict[str, dict[str, str]] = field(default_factory=dict)
    dms: dict[DmType, DiagnosticMessage] = field(default_factory=dict)


class EcuDiscovery:
    def __init__(
        self,
        parser: J1939Parser,
        audit: AuditService,
        db: Database | None = None,
        session_id: int | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._parser = parser
        self._audit = audit
        self._db = db
        self._session_id = session_id
        self._clock = clock
        self._wall_clock = wall_clock
        self._lock = threading.RLock()
        self._ecus: dict[int, _EcuState] = {}
        self._claims = AddressClaimTracker()
        self._rate_base: dict[int, tuple[float, int]] = {}  # sa -> (time, frames) at the previous snapshot
        self._rates: dict[int, float] = {}
        self._closed = False
        self._jobs: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._writer = threading.Thread(target=self._write_loop, name="ecu-discovery-writer", daemon=True)
        self._writer.start()
        parser.subscribe(self.on_message)
        parser.subscribe_new_sources(self.on_new_source)

    # --- writer thread: database rows and audit entries, in the order they happened ---

    def _write_loop(self) -> None:
        while (job := self._jobs.get()) is not None:
            try:
                job()
            except Exception:
                log.exception("ECU discovery could not store a result")
            finally:
                self._jobs.task_done()
        self._jobs.task_done()

    def _submit(self, job: Callable[[], None]) -> None:
        self._jobs.put(job)

    def flush(self) -> None:
        """Wait until every pending database/audit write is done (tests, and before closing)."""
        self._jobs.join()

    def _audit_later(self, action: str, details: dict[str, Any]) -> None:
        self._submit(lambda: self._audit.record(AuditCategory.SCAN, action, details, self._session_id))

    # --- inputs (listener thread) ---

    def on_new_source(self, source_address: int, _timestamp: float = 0.0) -> None:
        if source_address in (NULL_ADDRESS, GLOBAL_ADDRESS):
            return  # 0xFE ("Cannot Claim Address") and 0xFF are not ECU addresses
        with self._lock:
            self._ecu(source_address)

    def on_message(self, message: J1939Message) -> None:
        with self._lock:
            if self._closed:
                return
            claim = self._claims.feed(message)
            if claim is not None:
                self._on_claim(claim.outcome, claim.address, claim.name, claim.previous)
                return
            dm_type = DM_TYPE_BY_PGN.get(message.pgn)
            if dm_type is not None:
                try:
                    dm = decode_dm(message.data, dm_type, message.sa, message.timestamp)
                except ValueError:
                    log.debug("Malformed %s from 0x%02X: %s", dm_type, message.sa, message.data_text)
                    return
                self._on_dm(dm)
                return
            identification = decode_identification(message.pgn, message.data)
            if identification is not None:
                self._on_identification(message.sa, *identification)

    def _ecu(self, source_address: int) -> _EcuState:
        state = self._ecus.get(source_address)
        if state is None:
            state = _EcuState(source_address)
            self._ecus[source_address] = state
            now = self._wall_clock()
            if self._db is not None:
                self._submit(lambda: self._insert_ecu(state, now))
            preferred = PREFERRED_ADDRESSES.get(source_address)
            self._audit_later(
                "ecu_discovered",
                {"source_address": source_address, "preferred_name": preferred.i18n_key if preferred else None},
            )
        return state

    def _insert_ecu(self, state: _EcuState, now: datetime) -> None:
        assert self._db is not None
        with self._db.session() as session:
            row = Ecu(
                session_id=self._session_id,
                source_address=state.source_address,
                identification={},
                first_seen=now,
                last_seen=now,
            )
            session.add(row)
            session.flush()
            state.row_id = row.id

    def _update_row(self, state: _EcuState, **values: Any) -> None:
        if self._db is not None:
            self._submit(lambda: self._write_row(state, values))

    def _write_row(self, state: _EcuState, values: dict[str, Any]) -> None:
        if self._db is None or state.row_id is None:
            return
        with self._db.session() as session:
            row = session.get(Ecu, state.row_id)
            if row is not None:
                for key, value in values.items():
                    setattr(row, key, value)

    def _on_claim(self, outcome: ClaimOutcome, address: int, name: J1939Name, previous: J1939Name | None) -> None:
        details = {"outcome": outcome.value, "source_address": address, "name": name.hex}
        if previous is not None:
            details["other_name"] = previous.hex
        if outcome in (ClaimOutcome.CLAIMED, ClaimOutcome.WON_CONFLICT):
            state = self._ecu(address)
            if state.name == name:
                return  # the same claim again: nothing new
            state.name = name
            self._update_row(state, name_raw=name.hex, manufacturer_code=name.manufacturer_code, function=name.function)
        self._audit_later("address_claim", details)

    def _on_identification(self, source_address: int, kind: str, fields: dict[str, str]) -> None:
        state = self._ecu(source_address)
        if state.identification.get(kind) == fields:
            return
        state.identification[kind] = fields
        self._update_row(state, identification={k: dict(v) for k, v in state.identification.items()})
        self._audit_later("identification_received", {"source_address": source_address, "kind": kind, "fields": fields})

    def _on_dm(self, dm: DiagnosticMessage) -> None:
        state = self._ecu(dm.source_address)
        previous = state.dms.get(dm.dm_type)
        state.dms[dm.dm_type] = dm
        if previous is not None and previous.raw == dm.raw:
            return
        read_at = self._wall_clock()
        lamps = dm.lamps.as_dict()
        if self._db is not None and dm.dtcs:
            self._submit(lambda: self._insert_dtcs(state, dm, lamps, read_at))
        self._audit_later(
            "dm_received",
            {
                "source_address": dm.source_address,
                "dm_type": dm.dm_type.value,
                "dtcs": [{"spn": d.spn, "fmi": d.fmi, "oc": d.oc, "cm": d.cm} for d in dm.dtcs],
                "lamps_on": dm.lamps.lit(),
                "raw": dm.raw.hex(" ").upper(),
            },
        )

    def _insert_dtcs(self, state: _EcuState, dm: DiagnosticMessage, lamps: dict[str, Any], read_at: datetime) -> None:
        assert self._db is not None
        if state.row_id is None:
            return
        with self._db.session() as session:
            session.add_all(
                DtcReading(
                    session_id=self._session_id,
                    ecu_id=state.row_id,
                    dm_type=dm.dm_type.value,
                    spn=dtc.spn,
                    fmi=dtc.fmi,
                    oc=dtc.oc,
                    cm=dtc.cm,
                    lamp_status=lamps,
                    raw=dtc.raw,
                    read_at=read_at,
                )
                for dtc in dm.dtcs
            )

    # --- outputs (GUI thread) ---

    def snapshot(self) -> list[EcuInfo]:
        """All ECUs seen so far, sorted by source address, with frames/s since the previous snapshot."""
        now = self._clock()
        sources = self._parser.sources()
        with self._lock:
            result = []
            for address in sorted(self._ecus):
                state = self._ecus[address]
                activity = sources.get(address)
                frames = activity.frames if activity else 0
                base = self._rate_base.get(address)
                if base is None:
                    self._rate_base[address] = (now, frames)
                elif now - base[0] >= 0.5:
                    self._rates[address] = (frames - base[1]) / (now - base[0])
                    self._rate_base[address] = (now, frames)
                result.append(
                    EcuInfo(
                        source_address=address,
                        preferred=PREFERRED_ADDRESSES.get(address),
                        name=state.name,
                        identification={k: dict(v) for k, v in state.identification.items()},
                        frames=frames,
                        frames_per_second=self._rates.get(address, 0.0),
                        last_seen=activity.last_seen if activity else 0.0,
                        dm1=state.dms.get(DmType.DM1),
                        dm2=state.dms.get(DmType.DM2),
                    )
                )
            return result

    def close(self) -> None:
        """Stop listening, store last-seen times, write a summary audit entry and wait for all writes."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._parser.unsubscribe(self.on_message)
        ecus = self.snapshot()
        now = self._wall_clock()
        with self._lock:
            for state in self._ecus.values():
                self._update_row(state, last_seen=now)
        self._audit_later(
            "ecu_scan_finished",
            {
                "mode": "passive",
                "ecus": [
                    {
                        "source_address": ecu.source_address,
                        "name": ecu.name.hex if ecu.name else None,
                        "dm1_dtcs": len(ecu.dm1.dtcs) if ecu.dm1 else None,
                        "dm2_dtcs": len(ecu.dm2.dtcs) if ecu.dm2 else None,
                    }
                    for ecu in ecus
                ],
            },
        )
        self._jobs.put(None)
        self._writer.join(timeout=10)
