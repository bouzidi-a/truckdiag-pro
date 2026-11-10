"""Which real CAN adapters can be used on this PC (stage 07): driver present, right bitness, devices plugged in.

Nothing is ever downloaded or installed automatically: a missing driver gives a clear reason and the setup
guide (``docs/hardware-setup.md``) says where to get it from the vendor.
"""

from __future__ import annotations

import ctypes
import importlib
import logging
import struct
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

import can

from app.communication.adapters.base import PythonCanInterface
from app.communication.adapters.gs_usb import GsUsbInterface
from app.communication.adapters.kvaser import KvaserInterface
from app.communication.adapters.pcan import PcanInterface
from app.communication.adapters.slcan import CANABLE_USB_IDS, SlcanInterface
from app.communication.adapters.socketcan import SocketCanInterface
from app.communication.adapters.vector import VectorInterface

log = logging.getLogger(__name__)

PYTHON_BITS = struct.calcsize("P") * 8
ERROR_BAD_EXE_FORMAT = 193  # Windows: a 32-bit DLL in a 64-bit process (or the reverse)


class Reason(StrEnum):
    DRIVER_MISSING = "driver_missing"
    BITNESS_MISMATCH = "bitness_mismatch"
    PACKAGE_MISSING = "package_missing"
    NOT_THIS_PLATFORM = "not_this_platform"
    NO_DEVICE = "no_device"


@dataclass(frozen=True)
class Backend:
    key: str
    interface_class: type[PythonCanInterface]
    windows_dll: str | None = None  # vendor driver DLL that must be installed
    python_package: str | None = None  # extra Python package the backend needs
    linux_only: bool = False


BACKENDS: dict[str, Backend] = {
    b.key: b
    for b in (
        Backend("pcan", PcanInterface, windows_dll="PCANBasic"),
        Backend("kvaser", KvaserInterface, windows_dll="canlib32"),
        Backend("vector", VectorInterface, windows_dll="vxlapi64" if PYTHON_BITS == 64 else "vxlapi"),
        Backend("slcan", SlcanInterface, python_package="serial"),
        Backend("gs_usb", GsUsbInterface, python_package="gs_usb"),
        Backend("socketcan", SocketCanInterface, linux_only=True),
    )
}


@dataclass(frozen=True)
class DetectedDevice:
    backend: str
    device: str
    label: str


@dataclass(frozen=True)
class BackendStatus:
    backend: str
    usable: bool  # driver/package present on this PC
    reason: Reason | None = None
    detail: str = ""
    devices: tuple[DetectedDevice, ...] = field(default_factory=tuple)


def _load_dll(name: str) -> object:
    return ctypes.WinDLL(name)  # type: ignore[attr-defined]


class Detector:
    """Driver checks and device listing; the loaders are injectable so tests never need real drivers."""

    def __init__(
        self,
        platform: str = sys.platform,
        load_dll: Callable[[str], object] = _load_dll,
        import_module: Callable[[str], object] = importlib.import_module,
        list_configs: Callable[[str], list[dict]] = lambda backend: list(can.detect_available_configs(backend)),
        list_serial_ports: Callable[[], list] | None = None,
    ) -> None:
        self.platform = platform
        self._load_dll = load_dll
        self._import = import_module
        self._list_configs = list_configs
        self._list_serial_ports = list_serial_ports

    def driver(self, backend: Backend) -> tuple[Reason | None, str]:
        if backend.linux_only and not self.platform.startswith("linux"):
            return Reason.NOT_THIS_PLATFORM, "Linux only"
        if backend.windows_dll and self.platform.startswith("win"):
            try:
                self._load_dll(backend.windows_dll)
            except OSError as exc:
                if getattr(exc, "winerror", None) == ERROR_BAD_EXE_FORMAT:
                    return Reason.BITNESS_MISMATCH, f"{backend.windows_dll}.dll is not {PYTHON_BITS}-bit"
                return Reason.DRIVER_MISSING, f"{backend.windows_dll}.dll not found"
        if backend.python_package:
            try:
                self._import(backend.python_package)
            except ImportError:
                return Reason.PACKAGE_MISSING, f"Python package '{backend.python_package}' not installed"
        return None, ""

    def devices(self, backend: Backend) -> tuple[DetectedDevice, ...]:
        if backend.key == "slcan":
            return self._serial_devices()
        try:
            configs = self._list_configs(backend.key)
        except Exception as exc:  # drivers raise all kinds of errors while probing
            log.warning("Detecting %s devices failed: %s", backend.key, exc)
            return ()
        result = []
        for config in configs:
            channel = str(config.get("channel"))
            result.append(DetectedDevice(backend.key, channel, f"{backend.interface_class.product_name} · {channel}"))
        return tuple(result)

    def _serial_devices(self) -> tuple[DetectedDevice, ...]:
        if self._list_serial_ports is not None:
            ports = self._list_serial_ports()
        else:
            from serial.tools import list_ports

            ports = list_ports.comports()
        return tuple(
            DetectedDevice("slcan", port.device, f"CANable (slcan) · {port.device}")
            for port in ports
            if (getattr(port, "vid", None), getattr(port, "pid", None)) in CANABLE_USB_IDS
        )

    def status(self, key: str) -> BackendStatus:
        backend = BACKENDS[key]
        reason, detail = self.driver(backend)
        if reason is not None:
            return BackendStatus(key, False, reason, detail)
        devices = self.devices(backend)
        if not devices:
            return BackendStatus(key, True, Reason.NO_DEVICE, "", ())
        return BackendStatus(key, True, None, "", devices)

    def all(self) -> list[BackendStatus]:
        return [self.status(key) for key in BACKENDS]
