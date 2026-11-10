"""Registry of interface types. Stage 07 adds the real adapters (PCAN, Kvaser, Vector, CANable slcan / gs_usb,
SocketCAN); whether each one can be used on this PC is decided by ``app.communication.detect``."""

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
    from app.communication.detect import BACKENDS  # imported here: adapters import python-can backends lazily

    registry = InterfaceRegistry()
    registry.register(InterfaceType(SIMULATOR_KEY, "TruckDiag simulator", SimulatedInterface, is_simulation=True))
    for backend in BACKENDS.values():
        registry.register(InterfaceType(backend.key, backend.interface_class.product_name, backend.interface_class))
    return registry
