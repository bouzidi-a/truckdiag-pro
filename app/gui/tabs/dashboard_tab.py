"""Dashboard tab (stage 06): the connection and the key live values on large tiles, plus active fault count and
warning lamps. Always says where the values come from: LIVE, SIMULATION or PLAYBACK."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from app.gui.connector_texts import bitrate_text
from app.gui.widgets.value_tile import STATUS_COLORS, ValueTile
from app.i18n import tr
from app.protocols.j1939.signals import SignalStatus
from app.services.connection import ConnectionManager
from app.services.live_decoder import DataMode, LiveDataHub

REFRESH_MS = 250
COLUMNS = 4
SIGNAL_TILES = (
    "battery_potential", "engine_speed", "vehicle_speed", "coolant_temp", "oil_pressure", "fuel_delivery_pressure",
    "intake_manifold_pressure", "air_pressure",
)
UNVERIFIED_TILES = ("egr", "dpf")  # no verified public layout recorded: shown as "requires OEM verification"
MODE_COLORS = {DataMode.NONE: "#8a929c", DataMode.LIVE: "#067647", DataMode.SIMULATION: "#5e5ce6",
               DataMode.PLAYBACK: "#b54708"}
LAMP_ORDER = ("red_stop", "amber_warning", "mil", "protect")


class DashboardTab(QWidget):
    def __init__(self, manager: ConnectionManager, hub: LiveDataHub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.hub = hub
        self.mode_label = QLabel()
        self.mode_label.setObjectName("dashboardMode")
        self.connection_tile = ValueTile("dashboard.connection", compact=True)
        self.interface_tile = ValueTile("dashboard.interface", compact=True)
        self.bitrate_tile = ValueTile("dashboard.bitrate", compact=True)
        self.faults_tile = ValueTile("dashboard.active_faults")
        self.lamps_tile = ValueTile("dashboard.lamps", compact=True)
        self.signal_tiles = {key: ValueTile(f"signal.{key}") for key in SIGNAL_TILES}
        self.unverified_tiles = {key: ValueTile(f"dashboard.{key}") for key in UNVERIFIED_TILES}
        grid = QGridLayout()
        grid.setSpacing(12)
        tiles = [self.connection_tile, self.interface_tile, self.bitrate_tile, self.faults_tile,
                 *self.signal_tiles.values(), *self.unverified_tiles.values(), self.lamps_tile]
        for index, tile in enumerate(tiles):
            grid.addWidget(tile, *divmod(index, COLUMNS))
        for column in range(COLUMNS):
            grid.setColumnStretch(column, 1)  # equal columns: a long interface name must not widen one
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.mode_label)
        layout.addLayout(grid)
        layout.addStretch(1)
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.retranslate_ui()

    def refresh(self) -> None:
        mode = self.hub.mode
        self.mode_label.setText(tr(f"dashboard.mode.{mode.value}"))
        self.mode_label.setStyleSheet(f"background:{MODE_COLORS[mode]};color:white;font-weight:800;font-size:13pt;"
                                      "padding:6px 14px;border-radius:12px;")
        info = self.manager.info
        grey = STATUS_COLORS[SignalStatus.MISSING]
        if info is None:
            self.connection_tile.set_text("—", "", tr("status.not_connected"), grey)
            self.interface_tile.set_text("—", "", "", grey)
            self.bitrate_tile.set_text("—", "", "", grey)
        else:
            self.connection_tile.set_text(tr("dashboard.connected"), "", tr(f"bus_state.{self.manager.interface.bus_state().value}")
                                          if self.manager.interface else "")
            self.interface_tile.set_text(info.interface_name, "", info.channel)
            self.bitrate_tile.set_text(bitrate_text(info.bitrate))
        store = self.hub.store
        for key, tile in self.signal_tiles.items():
            tile.set_signal(store.signal(key) if store is not None else None)
        for tile in self.unverified_tiles.values():
            tile.set_text("—", "", tr("verification.requires_oem"), grey)
        self._show_faults()

    def _show_faults(self) -> None:
        discovery = self.manager.discovery if self.hub.mode is not DataMode.PLAYBACK else None
        if discovery is None:
            self.faults_tile.set_text("—", "", tr("dashboard.no_dm1"), STATUS_COLORS[SignalStatus.MISSING])
            self.lamps_tile.set_text("—", "", tr("dashboard.no_dm1"), STATUS_COLORS[SignalStatus.MISSING])
            return
        ecus = discovery.snapshot()
        count = sum(len(e.dm1.dtcs) for e in ecus if e.dm1)
        self.faults_tile.set_text(str(count), "", tr("dashboard.faults_hint"), "#b42318" if count else "")
        lit = {lamp for e in ecus if e.dm1 for lamp in e.dm1.lamps.lit()}
        if not lit:
            self.lamps_tile.set_text(tr("lamp.none"), "", "")
            return
        names = " · ".join(tr(f"lamp.{lamp}") for lamp in LAMP_ORDER if lamp in lit)
        color = "#b42318" if "red_stop" in lit else "#b54708"
        self.lamps_tile.set_text(str(len(lit)), "", names, color)

    def retranslate_ui(self) -> None:
        for tile in (self.connection_tile, self.interface_tile, self.bitrate_tile, self.faults_tile, self.lamps_tile,
                     *self.signal_tiles.values(), *self.unverified_tiles.values()):
            tile.retranslate_ui()
        self.refresh()
