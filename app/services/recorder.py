"""Recording live values to the database (stage 06).

Samples arrive on the listener thread (``LiveStore`` subscriber) and are only appended to a queue there; a small
writer thread inserts them in batches, so neither the bus nor the GUI ever waits for the disk. A recording can be
linked to the raw CAN log recorded at the same time, and can carry markers (notes at a point in time).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert

from app.models import LiveParameter, LiveSample, Recording, RecordingMarker
from app.protocols.j1939.signals import SignalCatalog
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database
from app.services.live_decoder import LiveStore, SignalValue

BATCH_SIZE = 1000
FLUSH_INTERVAL_S = 0.5


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def sync_parameters(db: Database, catalog: SignalCatalog) -> None:
    """Store the definitions in use, so a recording stays readable if the DBC is not loaded later."""
    with db.session() as session:
        for d in catalog.all():
            row = session.get(LiveParameter, d.key) or LiveParameter(key=d.key)
            row.spn, row.pgn, row.name_en, row.name_fr, row.unit = d.spn, d.pgn, d.name_en, d.name_fr, d.unit
            row.valid_min, row.valid_max, row.source, row.verification = d.valid_min, d.valid_max, d.source, d.verification
            session.merge(row)


@dataclass(frozen=True)
class RecordingSummary:
    recording_id: int
    samples: int
    duration_s: float


class Recorder:
    def __init__(
        self,
        db: Database,
        audit: AuditService,
        store: LiveStore,
        *,
        keys: set[str] | None = None,
        can_log_id: int | None = None,
        is_training: bool = False,
        notes: str = "",
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._db = db
        self._audit = audit
        self._store = store
        self._keys = keys
        self._can_log_id = can_log_id
        self._is_training = is_training
        self._notes = notes
        self._clock = clock
        self._wall_clock = wall_clock
        self._queue: deque[dict[str, Any]] = deque()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = 0.0
        self.written = 0
        self.recording_id: int | None = None

    def start(self) -> int:
        sync_parameters(self._db, self._store.catalog)
        with self._db.session() as session:
            row = Recording(started_at=self._wall_clock(), can_log_id=self._can_log_id, notes=self._notes,
                            is_training=self._is_training, sample_count=0)
            session.add(row)
            session.flush()
            self.recording_id = row.id
        self._t0 = self._clock()
        self._store.subscribe(self._on_sample)
        self._thread = threading.Thread(target=self._run, name="live-recorder", daemon=True)
        self._thread.start()
        self._audit.record(AuditCategory.USER_ACTION, "live_recording_started",
                           {"recording_id": self.recording_id, "can_log_id": self._can_log_id,
                            "signals": sorted(self._keys) if self._keys else "all", "training": self._is_training})
        return self.recording_id

    def _on_sample(self, sample: SignalValue) -> None:
        """Listener thread: only queue (deque.append is thread-safe and O(1))."""
        if self._keys is not None and sample.key not in self._keys:
            return
        self._queue.append({
            "recording_id": self.recording_id, "ts": sample.timestamp - self._t0, "sa": sample.source_address,
            "spn": sample.spn, "signal": sample.key, "value": sample.value, "status": sample.status.value,
        })

    def _run(self) -> None:
        while not self._stop.wait(FLUSH_INTERVAL_S):
            self.flush()
        self.flush()

    def flush(self) -> int:
        written = 0
        while self._queue:
            batch = []
            while self._queue and len(batch) < BATCH_SIZE:
                batch.append(self._queue.popleft())
            with self._db.session() as session:
                session.execute(insert(LiveSample), batch)
            written += len(batch)
        self.written += written
        return written

    @property
    def elapsed_s(self) -> float:
        return self._clock() - self._t0

    def add_marker(self, text: str) -> int:
        assert self.recording_id is not None
        with self._db.session() as session:
            row = RecordingMarker(recording_id=self.recording_id, ts=self.elapsed_s, text=text.strip())
            session.add(row)
            session.flush()
            marker_id = row.id
        self._audit.record(AuditCategory.USER_ACTION, "live_recording_marker",
                           {"recording_id": self.recording_id, "ts": round(self.elapsed_s, 2), "text": text.strip()})
        return marker_id

    def stop(self) -> RecordingSummary:
        self._store.unsubscribe(self._on_sample)
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self.flush()
        duration = self.elapsed_s
        assert self.recording_id is not None
        with self._db.session() as session:
            row = session.get(Recording, self.recording_id)
            assert row is not None
            row.ended_at = self._wall_clock()
            row.sample_count = self.written
        self._audit.record(AuditCategory.USER_ACTION, "live_recording_stopped",
                           {"recording_id": self.recording_id, "samples": self.written, "duration_s": round(duration, 1)})
        return RecordingSummary(self.recording_id, self.written, duration)
