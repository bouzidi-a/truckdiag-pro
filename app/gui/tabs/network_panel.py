"""Network panel (stage 02): ECUs found on the bus and a simple per-ECU DTC list.

Temporary DTC view: numbers only (SPN, FMI, OC, CM, lamps). Meanings and the full Fault codes tab come in stage 04.
Listen-only (D9): ECUs are found passively; DM2 and identification appear only if overheard.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGroupBox,
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.i18n import tr
from app.protocols.j1939.dm import DiagnosticMessage, LampFlash, LampState
from app.services.ecu_discovery import EcuDiscovery, EcuInfo

REFRESH_MS = 500
LIST_SEPARATOR = ", "
ID_SEPARATOR = " | "
_ECU_COLUMNS = ("network.col.address", "network.col.name", "network.col.j1939_name", "network.col.fps",
                "network.col.active", "network.col.identification")
_NAME_COLUMN = 2
_DTC_COLUMNS = ("network.col.ecu", "network.col.type", "network.col.spn", "network.col.fmi", "network.col.oc",
                "network.col.cm", "network.col.lamps", "network.col.note")


def address_text(address: int) -> str:
    return f"0x{address:02X} ({address})"


def ecu_name(ecu: EcuInfo) -> str:
    return tr(ecu.preferred.i18n_key) if ecu.preferred else tr("address.unknown")


def lamps_text(dm: DiagnosticMessage) -> str:
    parts = []
    for name in ("mil", "red_stop", "amber_warning", "protect"):
        lamp = getattr(dm.lamps, name)
        if lamp.state is LampState.ON:
            flashing = lamp.flash in (LampFlash.SLOW, LampFlash.FAST)
            parts.append(tr(f"lamp.{name}") + (tr("lamp.flashing") if flashing else ""))
    return LIST_SEPARATOR.join(parts) if parts else tr("lamp.none")


def identification_text(ecu: EcuInfo) -> str:
    texts = []
    for kind in ("component_id", "software_id", "ecu_id", "vehicle_id"):
        fields = ecu.identification.get(kind)
        if fields:
            values = LIST_SEPARATOR.join(v for v in fields.values() if v)
            texts.append(tr("network.id_entry", kind=tr(f"network.id.{kind}"), values=values))
    return ID_SEPARATOR.join(texts) if texts else tr("network.not_received")


def name_details(ecu: EcuInfo) -> str:
    """Tooltip of the NAME column: the decoded NAME fields shown as numbers."""
    if ecu.name is None:
        return tr("network.not_received")
    return tr(
        "network.name_details",
        hex=ecu.name.hex,
        function=ecu.name.function,
        manufacturer=ecu.name.manufacturer_code,
        instance=ecu.name.ecu_instance,
        industry_group=ecu.name.industry_group,
    )


def ecu_rows(ecus: list[EcuInfo]) -> list[tuple[str, ...]]:
    rows = []
    for ecu in ecus:
        name_text = ecu.name.hex if ecu.name is not None else tr("network.not_received")
        active = str(len(ecu.dm1.dtcs)) if ecu.dm1 is not None else tr("value.none")
        rows.append((address_text(ecu.source_address), ecu_name(ecu), name_text, f"{ecu.frames_per_second:.0f}",
                     active, identification_text(ecu)))
    return rows


def dtc_rows(ecus: list[EcuInfo]) -> list[tuple[str, ...]]:
    rows = []
    for ecu in ecus:
        for dm in (ecu.dm1, ecu.dm2):
            if dm is None:
                continue
            for dtc in dm.dtcs:
                rows.append((
                    f"0x{ecu.source_address:02X} {ecu_name(ecu)}",
                    tr(f"network.type.{dm.dm_type.value.lower()}"),
                    str(dtc.spn),
                    str(dtc.fmi),
                    str(dtc.oc) if dtc.oc_available else tr("network.oc_not_available"),
                    str(dtc.cm),
                    lamps_text(dm),
                    tr("network.legacy_format") if dtc.legacy_format else "",
                ))
    return rows


class NetworkPanel(QGroupBox):
    def __init__(self, discovery_source: Callable[[], EcuDiscovery | None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._discovery_source = discovery_source
        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.ecu_title = QLabel()
        self.ecu_table = self._table(len(_ECU_COLUMNS))
        self.dtc_title = QLabel()
        self.dtc_table = self._table(len(_DTC_COLUMNS))
        self.dtc_note = QLabel()
        self.dtc_note.setWordWrap(True)

        ecus = QWidget()
        ecus_layout = QVBoxLayout(ecus)
        ecus_layout.setContentsMargins(0, 0, 0, 0)
        ecus_layout.addWidget(self.ecu_title)
        ecus_layout.addWidget(self.ecu_table, 1)
        dtcs = QWidget()
        dtcs_layout = QVBoxLayout(dtcs)
        dtcs_layout.setContentsMargins(0, 0, 0, 0)
        dtcs_layout.addWidget(self.dtc_title)
        dtcs_layout.addWidget(self.dtc_table, 1)
        dtcs_layout.addWidget(self.dtc_note)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(ecus)
        self.splitter.addWidget(dtcs)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        layout = QVBoxLayout(self)
        layout.addWidget(self.note_label)
        layout.addWidget(self.splitter, 1)

        self._ecu_rows: list[tuple[str, ...]] = []
        self._dtc_rows: list[tuple[str, ...]] = []
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.retranslate_ui()

    @staticmethod
    def _table(columns: int) -> QTableWidget:
        table = QTableWidget(0, columns)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def refresh(self) -> None:
        discovery = self._discovery_source()
        if discovery is None:
            return  # not connected: keep showing the last result until the next connection
        ecus = discovery.snapshot()
        if self._fill(self.ecu_table, ecu_rows(ecus), "_ecu_rows"):
            for row, ecu in enumerate(ecus):
                self.ecu_table.item(row, _NAME_COLUMN).setToolTip(name_details(ecu))
        self._fill(self.dtc_table, dtc_rows(ecus), "_dtc_rows")

    def clear(self) -> None:
        self._fill(self.ecu_table, [], "_ecu_rows")
        self._fill(self.dtc_table, [], "_dtc_rows")

    def _fill(self, table: QTableWidget, rows: list[tuple[str, ...]], cache: str) -> bool:
        """Show ``rows``; returns False when nothing changed (keeps the user's selection and scroll position)."""
        if rows == getattr(self, cache):
            return False
        setattr(self, cache, rows)
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                item = QTableWidgetItem(text)
                item.setToolTip(text)  # full text when a column is too narrow
                table.setItem(r, c, item)
        return True

    def retranslate_ui(self) -> None:
        self.setTitle(tr("network.box"))
        self.note_label.setText(tr("network.passive_note"))
        self.ecu_title.setText(tr("network.ecus"))
        self.dtc_title.setText(tr("network.dtcs"))
        self.dtc_note.setText(tr("network.dtc_note"))
        self.ecu_table.setHorizontalHeaderLabels([tr(key) for key in _ECU_COLUMNS])
        self.dtc_table.setHorizontalHeaderLabels([tr(key) for key in _DTC_COLUMNS])
        self._ecu_rows, self._dtc_rows = [None], [None]  # type: ignore[list-item]  # force a rebuild in the new language
        self.refresh()
