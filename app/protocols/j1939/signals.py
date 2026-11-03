"""J1939 signal (SPN) definitions and decoding (stage 06).

Definitions come from the hand-written seed ``databases/seed/signals.yaml`` and, optionally, from a DBC file the
user loads (cantools); a DBC signal with the same key or the same (PGN, SPN) overrides the seed row. The same
definitions encode values for the training simulator, so simulator and decoder never disagree.

Decoding follows the J1939-71 data conventions (reference only): little-endian bit fields; for 8- and 16-bit
parameters the top values are reserved — all ones = "not available", 0xFE / 0xFExx = "error indicator"; for
2-bit status fields 3 = not available, 2 = error. A decoded value outside the definition's valid range is
reported as ``out_of_range`` (the value is kept so the user can see it).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.paths import project_root

SIGNALS_SEED = Path("databases") / "seed" / "signals.yaml"
KPA_PER_BAR = 100.0


class SignalStatus(StrEnum):
    OK = "ok"
    NOT_AVAILABLE = "not_available"
    ERROR = "error"
    OUT_OF_RANGE = "out_of_range"
    STALE = "stale"
    MISSING = "missing"  # never received


class SignalDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(pattern=r"^[a-z0-9_]+$")
    spn: int | None = Field(default=None, ge=0)
    pgn: int = Field(ge=0, le=0x3FFFF)
    pgn_name: str = ""
    name_en: str
    name_fr: str
    start_bit: int = Field(ge=0, le=63)
    bit_length: int = Field(ge=1, le=32)
    resolution: float
    offset: float = 0.0
    unit: str = ""
    display_unit: str | None = None  # "bar" for kPa pressures
    decimals: int = Field(default=1, ge=0, le=4)
    valid_min: float | None = None
    valid_max: float | None = None
    expected_period_s: float = Field(default=1.0, gt=0)
    source: str
    verification: str = "requires_oem_verification"

    @model_validator(mode="after")
    def _fits(self) -> SignalDefinition:
        if self.start_bit + self.bit_length > 64:
            raise ValueError(f"{self.key}: bits {self.start_bit}+{self.bit_length} do not fit in 8 bytes")
        if self.display_unit not in (None, "bar") or (self.display_unit == "bar" and self.unit != "kPa"):
            raise ValueError(f"{self.key}: only kPa → bar display conversion is supported")
        return self

    def name(self, language: str) -> str:
        return self.name_fr if language == "fr" else self.name_en

    # --- raw bit field ---

    def extract(self, data: bytes) -> int | None:
        if len(data) * 8 < self.start_bit + self.bit_length:
            return None
        whole = int.from_bytes(data, "little")
        return (whole >> self.start_bit) & ((1 << self.bit_length) - 1)

    def insert(self, data: bytes, raw: int) -> bytes:
        whole = int.from_bytes(data.ljust(8, b"\xff"), "little")
        mask = ((1 << self.bit_length) - 1) << self.start_bit
        whole = (whole & ~mask) | ((raw << self.start_bit) & mask)
        return whole.to_bytes(8, "little")

    @property
    def not_available_raw(self) -> int:
        return (1 << self.bit_length) - 1

    @property
    def error_raw(self) -> int:
        if self.bit_length == 2:
            return 0b10
        if self.bit_length >= 8:
            return 0xFE << (self.bit_length - 8)
        return self.not_available_raw  # short fields: no separate error pattern

    @property
    def valid_raw_max(self) -> int:
        """Largest raw value that carries data (J1939: up to 0xFA / 0xFAFF / 0xFAFFFFFF)."""
        if self.bit_length >= 8:
            return (0xFB << (self.bit_length - 8)) - 1
        if self.bit_length == 2:
            return 1
        return self.not_available_raw - 1

    # --- physical values ---

    def raw_status(self, raw: int) -> SignalStatus:
        if raw <= self.valid_raw_max:
            return SignalStatus.OK
        if raw == self.not_available_raw or (self.bit_length >= 16 and raw >= 0xFF << (self.bit_length - 8)):
            return SignalStatus.NOT_AVAILABLE
        return SignalStatus.ERROR  # error pattern, or a reserved value

    def decode(self, data: bytes) -> Decoded:
        raw = self.extract(data)
        if raw is None:
            return Decoded(SignalStatus.ERROR, None, None)
        status = self.raw_status(raw)
        if status is not SignalStatus.OK:
            return Decoded(status, None, raw)
        value = raw * self.resolution + self.offset
        if (self.valid_min is not None and value < self.valid_min) or (
            self.valid_max is not None and value > self.valid_max
        ):
            return Decoded(SignalStatus.OUT_OF_RANGE, value, raw)
        return Decoded(SignalStatus.OK, value, raw)

    def encode_raw(self, value: float) -> int:
        raw = round((value - self.offset) / self.resolution)
        return max(0, min(self.valid_raw_max, raw))

    def display(self, value: float) -> tuple[float, str]:
        """(value, unit) as shown to the user (kPa → bar)."""
        if self.display_unit == "bar":
            return value / KPA_PER_BAR, "bar"
        return value, self.unit

    def display_text(self, value: float) -> str:
        shown, unit = self.display(value)
        return f"{shown:.{self.decimals}f} {unit}".strip()

    def range_text(self) -> str:
        if self.valid_min is None or self.valid_max is None:
            return "—"
        low, unit = self.display(self.valid_min)
        high, _ = self.display(self.valid_max)
        return f"{low:g} – {high:g} {unit}".strip()


@dataclass(frozen=True)
class Decoded:
    status: SignalStatus
    value: float | None
    raw: int | None


class SignalSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_version: int = Field(ge=1)
    source: str = ""
    signals: list[SignalDefinition]


class SignalCatalog:
    """All known signal definitions, grouped by PGN."""

    def __init__(self, definitions: list[SignalDefinition] | None = None) -> None:
        self._by_key: dict[str, SignalDefinition] = {}
        self.dbc_file: str | None = None
        for definition in definitions or []:
            self.add(definition)

    @classmethod
    def from_seed(cls, path: Path | None = None) -> SignalCatalog:
        path = path or project_root() / SIGNALS_SEED
        seed = SignalSeed.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        keys = [s.key for s in seed.signals]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate signal keys in the seed")
        return cls(seed.signals)

    def add(self, definition: SignalDefinition) -> None:
        """Add, or replace a definition with the same key or the same (PGN, SPN)."""
        for key, existing in list(self._by_key.items()):
            if definition.spn is not None and (existing.pgn, existing.spn) == (definition.pgn, definition.spn):
                del self._by_key[key]
        self._by_key[definition.key] = definition

    def get(self, key: str) -> SignalDefinition:
        return self._by_key[key]

    def __contains__(self, key: object) -> bool:
        return key in self._by_key

    def all(self) -> list[SignalDefinition]:
        return sorted(self._by_key.values(), key=lambda d: (d.pgn, d.start_bit))

    def for_pgn(self, pgn: int) -> list[SignalDefinition]:
        return [d for d in self._by_key.values() if d.pgn == pgn]

    @property
    def pgns(self) -> set[int]:
        return {d.pgn for d in self._by_key.values()}

    def load_dbc(self, path: Path) -> int:
        """Add the signals of a J1939 DBC file (cantools). Returns how many were added."""
        import cantools  # imported lazily: only needed when the user loads a DBC

        database = cantools.database.load_file(str(path), strict=False)
        added = 0
        for message in database.messages:
            if not message.is_extended_frame:
                continue
            pgn = _pgn_from_id(message.frame_id)
            for signal in message.signals:
                if signal.byte_order != "little_endian" or signal.is_multiplexer or signal.multiplexer_ids:
                    continue
                spn = _spn_attribute(signal)
                key = "dbc_" + "".join(ch if ch.isalnum() else "_" for ch in signal.name.lower())
                self.add(SignalDefinition(
                    key=key, spn=spn, pgn=pgn, pgn_name=message.name, name_en=signal.name, name_fr=signal.name,
                    start_bit=signal.start, bit_length=signal.length, resolution=float(signal.scale),
                    offset=float(signal.offset), unit=signal.unit or "",
                    valid_min=signal.minimum, valid_max=signal.maximum,
                    expected_period_s=(message.cycle_time / 1000.0) if message.cycle_time else 1.0,
                    source=f"imported: {path.name}", verification="imported",
                ))
                added += 1
        self.dbc_file = path.name
        return added


def _pgn_from_id(frame_id: int) -> int:
    pdu_format = (frame_id >> 16) & 0xFF
    data_page = (frame_id >> 24) & 0x03
    pdu_specific = (frame_id >> 8) & 0xFF
    pgn = (data_page << 16) | (pdu_format << 8)
    return pgn | pdu_specific if pdu_format >= 240 else pgn


def _spn_attribute(signal: object) -> int | None:
    attributes = getattr(getattr(signal, "dbc", None), "attributes", {}) or {}
    spn = attributes.get("SPN")
    return int(spn.value) if spn is not None else None
