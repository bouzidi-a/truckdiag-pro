"""Registry of interface types, so stage 07 can add real adapters without touching callers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.communication.interface import HardwareInterface
from app.communication.simulated import SimulatedInterface

SIMULATOR_KEY = "simulator"


@dataclass(frozen=True)
class InterfaceType:
    key: str
    display_name: str
    factory: Callable[[], HardwareInterface]
    is_simulation: bool = False


class InterfaceRegistry:
    def __init__(self) -> None:
        self._types: dict[str, InterfaceType] = {}

    def register(self, interface_type: InterfaceType) -> None:
        if interface_type.key in self._types:
            raise ValueError(f"Interface type {interface_type.key!r} already registered")
        self._types[interface_type.key] = interface_type

    def get(self, key: str) -> InterfaceType:
        try:
            return self._types[key]
        except KeyError:
            raise KeyError(f"Unknown interface type {key!r}") from None

    def available(self) -> list[InterfaceType]:
        """Interface types that can be used now. The simulator is always listed first."""
        return sorted(self._types.values(), key=lambda t: (not t.is_simulation, t.display_name))

    def create(self, key: str) -> HardwareInterface:
        return self.get(key).factory()


def default_registry() -> InterfaceRegistry:
    registry = InterfaceRegistry()
    registry.register(InterfaceType(SIMULATOR_KEY, "TruckDiag simulator", SimulatedInterface, is_simulation=True))
    return registry
