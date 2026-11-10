"""Compare two scan snapshots (stage 08): what is new, cleared or still present after a repair.

A DTC is identified by (source address, SPN, FMI). "new": in the later scan only; "cleared": in the earlier
scan only; "still_present": in both. DM1 (active) and DM2 (previously active) are compared separately.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.services.scan_snapshots import SavedScanSnapshot


@dataclass(frozen=True)
class DtcKey:
    source_address: int
    spn: int
    fmi: int


@dataclass(frozen=True)
class ScanComparison:
    dm_type: str  # "DM1" or "DM2"
    new: tuple[DtcKey, ...] = ()
    cleared: tuple[DtcKey, ...] = ()
    still_present: tuple[DtcKey, ...] = ()

    @property
    def unchanged(self) -> bool:
        return not self.new and not self.cleared


def _dtcs(snapshot: SavedScanSnapshot, dm_key: str) -> set[DtcKey]:
    keys: set[DtcKey] = set()
    for ecu in snapshot.payload.get("ecus", []):
        dm = ecu.get(dm_key)
        if not dm:
            continue
        sa = dm.get("source_address", ecu.get("source_address"))
        for dtc in dm.get("dtcs", []):
            keys.add(DtcKey(sa, dtc["spn"], dtc["fmi"]))
    return keys


def compare_snapshots(before: SavedScanSnapshot, after: SavedScanSnapshot) -> dict[str, ScanComparison]:
    """Compare DM1 and DM2 of the pre-repair ``before`` and the post-repair ``after`` scans."""
    result: dict[str, ScanComparison] = {}
    for dm_type, dm_key in (("DM1", "dm1"), ("DM2", "dm2")):
        old, new = _dtcs(before, dm_key), _dtcs(after, dm_key)
        result[dm_type] = ScanComparison(
            dm_type=dm_type,
            new=tuple(sorted(new - old, key=_order)),
            cleared=tuple(sorted(old - new, key=_order)),
            still_present=tuple(sorted(old & new, key=_order)),
        )
    return result


def _order(key: DtcKey) -> tuple[int, int, int]:
    return (key.source_address, key.spn, key.fmi)
