"""PEAK PCAN (PCAN-USB and family) through the PCAN-Basic driver. Hardware listen-only: yes (PCAN_LISTEN_ONLY,
python-can ``state=BusState.PASSIVE``). Bus status from ``PCAN_GetStatus`` (light / heavy / passive / bus-off)."""

from __future__ import annotations

from typing import Any

import can

from app.communication.adapters.base import PythonCanInterface
from app.communication.interface import BusState

# PCAN-Basic status bits (PCANBasic.h, as exposed by python-can's pcan.basic)
PCAN_ERROR_BUSLIGHT = 0x00004
PCAN_ERROR_BUSHEAVY = 0x00008
PCAN_ERROR_BUSOFF = 0x00010
PCAN_ERROR_BUSPASSIVE = 0x40000


def status_to_bus_state(status: int) -> BusState:
    if status & PCAN_ERROR_BUSOFF:
        return BusState.BUS_OFF
    if status & PCAN_ERROR_BUSPASSIVE:
        return BusState.PASSIVE
    if status & (PCAN_ERROR_BUSHEAVY | PCAN_ERROR_BUSLIGHT):
        return BusState.WARNING
    return BusState.ACTIVE


class PcanInterface(PythonCanInterface):
    backend = "pcan"
    product_name = "PEAK PCAN"
    hardware_listen_only = True

    def listen_only_kwargs(self) -> dict[str, Any]:
        return {"state": can.BusState.PASSIVE}  # python-can: PASSIVE = PCAN listen-only mode

    def read_status(self) -> BusState:
        assert self._bus is not None
        return status_to_bus_state(int(self._bus.status()))  # type: ignore[attr-defined]
