"""Request PGN 59904 (SAE J1939-21 §5.4.2): build and parse requests — for whitelisted, read-only PGNs only.

Owner decision D9 (2026-10-25): the application stays **listen-only**, so no application code hands a request to
the transmit guard (which refuses everything anyway). The builder exists so the whitelist is defined and tested
in one place, and the simulated ECUs use ``parse_request`` to answer requests in simulator tests.

Request data: 3 bytes, the requested PGN little-endian. Destination 0xFF = "all nodes answer".
"""

from __future__ import annotations

from app.communication.frame import CanFrame
from app.protocols.j1939.constants import (
    GLOBAL_ADDRESS,
    PGN_ADDRESS_CLAIMED,
    PGN_COMPONENT_ID,
    PGN_DM1,
    PGN_DM2,
    PGN_ECU_ID,
    PGN_REQUEST,
    PGN_SOFTWARE_ID,
    PGN_VEHICLE_ID,
)
from app.protocols.j1939.identifier import build_id
from app.protocols.j1939.message import J1939Message

# Read-only parameter groups a request may ask for (stage 02 plan, level-1 allow list). No DM3, DM11 or anything
# that changes an ECU.
READ_REQUEST_WHITELIST: frozenset[int] = frozenset(
    {
        PGN_ADDRESS_CLAIMED,
        PGN_DM1,
        PGN_DM2,
        PGN_COMPONENT_ID,
        PGN_SOFTWARE_ID,
        PGN_ECU_ID,
        PGN_VEHICLE_ID,
    }
)

REQUEST_PRIORITY = 6  # J1939-21 default priority for Request


class RequestNotAllowedError(PermissionError):
    """The PGN is not on the read-only whitelist."""


def build_request(pgn: int, sa: int, da: int = GLOBAL_ADDRESS) -> CanFrame:
    """CAN frame asking ``da`` (or everyone) for ``pgn``. Building is not sending: nothing here touches a bus."""
    if pgn not in READ_REQUEST_WHITELIST:
        raise RequestNotAllowedError(f"PGN {pgn} is not on the read-only request whitelist")
    return CanFrame(
        arbitration_id=build_id(PGN_REQUEST, sa, da, REQUEST_PRIORITY),
        is_extended=True,
        data=pgn.to_bytes(3, "little"),
    )


def parse_request(message: J1939Message) -> int | None:
    """Requested PGN if ``message`` is a Request, else None."""
    if message.pgn != PGN_REQUEST or len(message.data) < 3:
        return None
    return int.from_bytes(message.data[:3], "little")
