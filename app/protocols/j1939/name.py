"""The 64-bit J1939 NAME carried in Address Claimed (SAE J1939-81 §4.1.1).

Bit positions (0 = least significant), sent little-endian in the 8 data bytes::

    0..20  identity number (21 bits)        49..55 vehicle system (7 bits)
    21..31 manufacturer code (11 bits)      56..59 vehicle system instance (4 bits)
    32..34 ECU instance (3 bits)            60..62 industry group (3 bits)
    35..39 function instance (5 bits)       63     arbitrary address capable (1 bit)
    40..47 function (8 bits)
    48     reserved
"""

from __future__ import annotations

from dataclasses import dataclass

# (field, first bit, width) — J1939-81 §4.1.1
_FIELDS = (
    ("identity_number", 0, 21),
    ("manufacturer_code", 21, 11),
    ("ecu_instance", 32, 3),
    ("function_instance", 35, 5),
    ("function", 40, 8),
    ("reserved", 48, 1),
    ("vehicle_system", 49, 7),
    ("vehicle_system_instance", 56, 4),
    ("industry_group", 60, 3),
    ("arbitrary_address_capable", 63, 1),
)


@dataclass(frozen=True, slots=True)
class J1939Name:
    identity_number: int = 0
    manufacturer_code: int = 0
    ecu_instance: int = 0
    function_instance: int = 0
    function: int = 0
    reserved: int = 0
    vehicle_system: int = 0
    vehicle_system_instance: int = 0
    industry_group: int = 0
    arbitrary_address_capable: int = 0

    def __post_init__(self) -> None:
        for name, _start, width in _FIELDS:
            value = getattr(self, name)
            if not 0 <= value < (1 << width):
                raise ValueError(f"NAME field {name} out of range: {value}")

    @classmethod
    def from_int(cls, value: int) -> J1939Name:
        if not 0 <= value < (1 << 64):
            raise ValueError("NAME is a 64-bit value")
        return cls(**{name: (value >> start) & ((1 << width) - 1) for name, start, width in _FIELDS})

    @classmethod
    def from_bytes(cls, data: bytes) -> J1939Name:
        if len(data) < 8:
            raise ValueError("NAME needs 8 bytes")
        return cls.from_int(int.from_bytes(data[:8], "little"))

    def to_int(self) -> int:
        value = 0
        for name, start, _width in _FIELDS:
            value |= getattr(self, name) << start
        return value

    def to_bytes(self) -> bytes:
        return self.to_int().to_bytes(8, "little")

    @property
    def hex(self) -> str:
        return f"{self.to_int():016X}"
