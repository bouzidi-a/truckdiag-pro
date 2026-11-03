"""Export a live-data recording to CSV or JSON (stage 06), with units and status for every sample.

CSV follows the UI language so it opens directly in Excel: French uses ";" and decimal commas, English "," and
points; a UTF-8 BOM makes Excel read "°C" correctly. Pressures are exported in bar (the display unit) — the JSON
also keeps the decoded value in its J1939 unit.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.models import LiveParameter, LiveSample, Recording, RecordingMarker
from app.protocols.j1939.signals import KPA_PER_BAR, SignalCatalog
from app.services.db import Database

CSV_COLUMNS = ("time_utc", "t_s", "source_address", "spn", "signal", "name", "value", "unit", "status")
CSV_FORMATS = {"fr": (";", ","), "en": (",", ".")}  # (delimiter, decimal mark)


@dataclass(frozen=True)
class RecordingData:
    id: int
    started_at: datetime
    ended_at: datetime | None
    can_log_id: int | None
    notes: str
    is_training: bool
    markers: list[tuple[float, str]]
    samples: list[LiveSample]
    parameters: dict[str, LiveParameter]


def list_recordings(db: Database) -> list[Recording]:
    with db.session() as session:
        rows = session.scalars(select(Recording).order_by(Recording.id.desc())).all()
        for row in rows:
            session.expunge(row)
        return list(rows)


def load_recording(db: Database, recording_id: int) -> RecordingData:
    with db.session() as session:
        row = session.get(Recording, recording_id)
        if row is None:
            raise KeyError(recording_id)
        samples = session.scalars(
            select(LiveSample).where(LiveSample.recording_id == recording_id).order_by(LiveSample.ts, LiveSample.id)
        ).all()
        markers = session.scalars(
            select(RecordingMarker).where(RecordingMarker.recording_id == recording_id).order_by(RecordingMarker.ts)
        ).all()
        parameters = {p.key: p for p in session.scalars(select(LiveParameter)).all()}
        for item in (*samples, *parameters.values()):
            session.expunge(item)
        return RecordingData(row.id, row.started_at, row.ended_at, row.can_log_id, row.notes, row.is_training,
                             [(m.ts, m.text) for m in markers], list(samples), parameters)


def _display(sample: LiveSample, data: RecordingData, catalog: SignalCatalog, language: str) -> tuple[str, float | None, str]:
    """(name, display value, display unit) — catalog first, then the stored parameter cache."""
    if sample.signal in catalog:
        definition = catalog.get(sample.signal)
        name = definition.name(language)
        if sample.value is None:
            return name, None, definition.display(0.0)[1]
        value, unit = definition.display(sample.value)
        return name, value, unit
    parameter = data.parameters.get(sample.signal)
    name = (parameter.name_fr if language == "fr" else parameter.name_en) if parameter else sample.signal
    unit = parameter.unit if parameter else ""
    if unit == "kPa" and sample.value is not None:
        return name, sample.value / KPA_PER_BAR, "bar"
    return name, sample.value, unit


def _number(value: float | None, decimal: str) -> str:
    if value is None:
        return ""
    text = f"{value:.6g}" if abs(value) < 1e6 else f"{value:.0f}"
    return text.replace(".", decimal)


def export_csv(db: Database, recording_id: int, path: Path, catalog: SignalCatalog, language: str = "en") -> int:
    data = load_recording(db, recording_id)
    delimiter, decimal = CSV_FORMATS.get(language, CSV_FORMATS["en"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow(CSV_COLUMNS)
        for sample in data.samples:
            name, value, unit = _display(sample, data, catalog, language)
            wall = data.started_at + timedelta(seconds=sample.ts)
            writer.writerow([
                wall.isoformat(timespec="milliseconds"), _number(round(sample.ts, 3), decimal), sample.sa,
                "" if sample.spn is None else sample.spn, sample.signal, name, _number(value, decimal), unit,
                sample.status,
            ])
    return len(data.samples)


def export_json(db: Database, recording_id: int, path: Path, catalog: SignalCatalog, language: str = "en") -> int:
    data = load_recording(db, recording_id)
    samples: list[dict[str, Any]] = []
    for sample in data.samples:
        name, value, unit = _display(sample, data, catalog, language)
        samples.append({"t_s": round(sample.ts, 3), "source_address": sample.sa, "spn": sample.spn,
                        "signal": sample.signal, "name": name, "value": value, "unit": unit,
                        "raw_unit_value": sample.value, "status": sample.status})
    document = {
        "recording": {"id": data.id, "started_at_utc": data.started_at.isoformat(), "can_log_id": data.can_log_id,
                      "ended_at_utc": data.ended_at.isoformat() if data.ended_at else None,
                      "notes": data.notes, "is_training": data.is_training},
        "markers": [{"t_s": round(ts, 3), "text": text} for ts, text in data.markers],
        "samples": samples,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(samples)
