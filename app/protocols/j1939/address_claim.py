"""Address claim (SAE J1939-81 §4.2): which NAME owns which source address — observed passively.

An ECU announces ``Address Claimed`` (PGN 60928) with its NAME in the 8 data bytes, from the address it claims.
If two NAMEs claim the same address, the one with the **lower NAME value wins** (J1939-81 §4.4.3); the loser
must claim another address or send ``Cannot Claim Address`` (the same PGN from the null address 0xFE).

The tool itself claims no address: in listen-only (D9) it sends nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.protocols.j1939.constants import NULL_ADDRESS, PGN_ADDRESS_CLAIMED
from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.name import J1939Name


class ClaimOutcome(StrEnum):
    CLAIMED = "claimed"  # new owner of a free address, or the same NAME claiming again
    WON_CONFLICT = "won_conflict"  # took the address from a NAME with a higher value
    LOST_CONFLICT = "lost_conflict"  # claimed an address owned by a lower NAME: ignored
    CANNOT_CLAIM = "cannot_claim"  # sent "Cannot Claim Address" (source 0xFE)


@dataclass(frozen=True)
class ClaimEvent:
    outcome: ClaimOutcome
    address: int
    name: J1939Name
    previous: J1939Name | None = None  # the other NAME in a conflict


def parse_address_claimed(message: J1939Message) -> J1939Name | None:
    """NAME from an Address Claimed message, or None if ``message`` is not one."""
    if message.pgn != PGN_ADDRESS_CLAIMED or len(message.data) < 8:
        return None
    return J1939Name.from_bytes(message.data)


class AddressClaimTracker:
    def __init__(self) -> None:
        self._owners: dict[int, J1939Name] = {}
        self.cannot_claim: list[J1939Name] = []

    @property
    def owners(self) -> dict[int, J1939Name]:
        return dict(self._owners)

    def name_of(self, address: int) -> J1939Name | None:
        return self._owners.get(address)

    def feed(self, message: J1939Message) -> ClaimEvent | None:
        name = parse_address_claimed(message)
        if name is None:
            return None
        address = message.sa
        self._release(name, keep=address)
        if address == NULL_ADDRESS:
            if name not in self.cannot_claim:
                self.cannot_claim.append(name)
            return ClaimEvent(ClaimOutcome.CANNOT_CLAIM, address, name)
        current = self._owners.get(address)
        if current is None or current == name:
            self._owners[address] = name
            return ClaimEvent(ClaimOutcome.CLAIMED, address, name)
        if name.to_int() < current.to_int():
            self._owners[address] = name
            return ClaimEvent(ClaimOutcome.WON_CONFLICT, address, name, current)
        return ClaimEvent(ClaimOutcome.LOST_CONFLICT, address, name, current)

    def _release(self, name: J1939Name, keep: int) -> None:
        """A NAME owns one address: drop it from any other address it held before."""
        for address, owner in list(self._owners.items()):
            if owner == name and address != keep:
                del self._owners[address]
