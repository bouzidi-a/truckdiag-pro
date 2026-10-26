"""Identification strings: Component ID, Software ID, ECU ID, VIN (SAE J1939-71).

All are ASCII fields separated by ``*`` (J1939-71 uses "*" as the field delimiter):

* Component ID (PGN 65259): make * model * serial number * unit number
* Software ID (PGN 65242): byte 1 = number of software identification fields, then fields each ending in ``*``
* ECU ID (PGN 64965): part number * serial number * location * type * manufacturer name * hardware ID
* Vehicle ID (PGN 65260): VIN ending in ``*``

In listen-only (D9) these are only decoded when overheard (they are normally sent on request).
"""

from __future__ import annotations

from app.protocols.j1939.constants import PGN_COMPONENT_ID, PGN_ECU_ID, PGN_SOFTWARE_ID, PGN_VEHICLE_ID

IDENTIFICATION_FIELDS: dict[int, tuple[str, tuple[str, ...]]] = {
    PGN_COMPONENT_ID: ("component_id", ("make", "model", "serial_number", "unit_number")),
    PGN_SOFTWARE_ID: ("software_id", ()),  # variable number of fields
    PGN_ECU_ID: ("ecu_id", ("part_number", "serial_number", "location", "type", "manufacturer", "hardware_id")),
    PGN_VEHICLE_ID: ("vehicle_id", ("vin",)),
}


def _ascii_fields(data: bytes) -> list[str]:
    text = data.rstrip(b"\xff\x00").decode("ascii", errors="replace")
    fields = text.split("*")
    if fields and fields[-1] == "":
        fields.pop()  # trailing delimiter
    return [field.strip() for field in fields]


def decode_identification(pgn: int, data: bytes) -> tuple[str, dict[str, str]] | None:
    """(kind, fields) for an identification PGN, else None. Unknown extra fields are kept as ``field_N``."""
    spec = IDENTIFICATION_FIELDS.get(pgn)
    if spec is None:
        return None
    kind, names = spec
    if pgn == PGN_SOFTWARE_ID:
        count = data[0] if data else 0
        fields = _ascii_fields(data[1:])[:count] if count else _ascii_fields(data[1:])
        return kind, {f"software_{i + 1}": value for i, value in enumerate(fields)}
    fields = _ascii_fields(data)
    result = {}
    for index, value in enumerate(fields):
        key = names[index] if index < len(names) else f"field_{index + 1}"
        result[key] = value
    return kind, result
