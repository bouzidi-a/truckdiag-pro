"""Graphs tab (stage 06): real-time plots of the signals ticked in the Live data tab (PyQtGraph, owner decision
D4). One plot per signal, time axes linked, time-window selector, pause, cursor read-out, PNG export (reused by
the PDF report in stage 12). Gaps (missing, error, not available, stale) stay gaps: nothing is interpolated.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.i18n import current_language, tr
from app.services.audit import AuditService
from app.services.live_decoder import LiveDataHub

REFRESH_MS = 200
WINDOWS_S = (30, 60, 300, 600)
CURSOR_SEPARATOR = " · "
COLORS = ("#0a84ff", "#ff9f0a", "#30d158", "#ff375f", "#bf5af2", "#64d2ff")


class GraphsTab(QWidget):
    def __init__(self, hub: LiveDataHub, audit: AuditService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self._audit = audit
        self.ask_path: Callable[[str, str], Path | None] = self._ask_path

        self.mode_label = QLabel()
        self.window_combo = QComboBox()
        for seconds in WINDOWS_S:
            self.window_combo.addItem("", seconds)
        self.window_combo.setCurrentIndex(1)
        self.pause_check = QCheckBox()
        self.export_button = QPushButton()
        self.export_button.clicked.connect(self.export_png)
        self.cursor_label = QLabel()
        self.hint_label = QLabel()
        self.hint_label.setObjectName("secondary")
        top = QHBoxLayout()
        top.addWidget(self.mode_label)
        top.addWidget(self.window_combo)
        top.addWidget(self.pause_check)
        top.addWidget(self.export_button)
        top.addWidget(self.cursor_label, 1)

        pg.setConfigOptions(antialias=True)
        self.canvas = pg.GraphicsLayoutWidget()
        self.canvas.setBackground(None)
        self.plots: dict[tuple[str, int], tuple[pg.PlotItem, pg.PlotDataItem, pg.InfiniteLine]] = {}
        self._mouse_proxy = pg.SignalProxy(self.canvas.scene().sigMouseMoved, rateLimit=30, slot=self._on_mouse)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.hint_label)
        layout.addWidget(self.canvas, 1)
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.retranslate_ui()

    # --- plots ---

    def _rebuild(self, selection: list[tuple[str, int]]) -> None:
        self.canvas.clear()
        self.plots.clear()
        store = self.hub.store
        first: pg.PlotItem | None = None
        for row, key in enumerate(selection):
            plot = self.canvas.addPlot(row=row, col=0)
            plot.showGrid(x=True, y=True, alpha=0.25)
            if store is not None and key[0] in store.catalog:
                definition = store.catalog.get(key[0])
                plot.setTitle(f"{definition.name(current_language())} · 0x{key[1]:02X}")
                plot.setLabel("left", definition.display(0.0)[1])
            plot.setLabel("bottom", tr("graphs.time_axis"))
            if first is None:
                first = plot
            else:
                plot.setXLink(first)
            curve = plot.plot(pen=pg.mkPen(COLORS[row % len(COLORS)], width=2), connect="finite")
            cursor = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen("#8a929c", style=Qt.PenStyle.DashLine))
            plot.addItem(cursor, ignoreBounds=True)
            self.plots[key] = (plot, curve, cursor)

    def series(self, key: tuple[str, int]) -> tuple[list[float], list[float]]:
        """(times relative to now, display values) inside the time window; NaN where there is no valid value."""
        store = self.hub.store
        if store is None or key[0] not in store.catalog:
            return [], []
        definition = store.catalog.get(key[0])
        now = store.clock()
        window = self.window_combo.currentData()
        xs, ys = [], []
        for t, value in store.history(*key):
            if t < now - window:
                continue
            xs.append(t - now)
            ys.append(definition.display(value)[0] if value is not None else math.nan)
        return xs, ys

    def refresh(self) -> None:
        self.mode_label.setText(tr(f"dashboard.mode.{self.hub.mode.value}"))
        selection = sorted(self.hub.selected)
        if selection != sorted(self.plots):
            self._rebuild(selection)
        self.hint_label.setVisible(not selection)
        if self.pause_check.isChecked():
            return
        window = self.window_combo.currentData()
        for key, (plot, curve, _cursor) in self.plots.items():
            xs, ys = self.series(key)
            curve.setData(xs, ys, connect="finite")
            plot.setXRange(-window, 0, padding=0)

    def _on_mouse(self, event: tuple) -> None:
        position = event[0]
        texts = []
        for key, (plot, curve, cursor) in self.plots.items():
            if not plot.sceneBoundingRect().contains(position):
                continue
            x = plot.vb.mapSceneToView(position).x()
            for other_plot, _curve, other_cursor in self.plots.values():
                other_cursor.setPos(x)
            xs, ys = curve.getData()
            if xs is not None and len(xs):
                index = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
                value = ys[index]
                texts.append(tr("graphs.cursor", seconds=f"{xs[index]:.1f}",
                                value="—" if math.isnan(value) else f"{value:.2f}"))
        if texts:
            self.cursor_label.setText(CURSOR_SEPARATOR.join(texts))

    def export_png(self) -> Path | None:
        if not self.plots:
            return None
        path = self.ask_path(tr("graphs.export"), "graph.png")
        if path is None:
            return None
        from pyqtgraph.exporters import ImageExporter

        exporter = ImageExporter(self.canvas.scene())
        exporter.parameters()["width"] = max(800, self.canvas.width())
        exporter.export(str(path))
        self._audit.record("user_action", "graph_exported",
                           {"file": str(path), "signals": [f"{k}@0x{sa:02X}" for k, sa in self.plots]})
        return path

    def _ask_path(self, title: str, default: str) -> Path | None:
        name, _ = QFileDialog.getSaveFileName(self, title, default, "PNG (*.png)")
        return Path(name) if name else None

    def retranslate_ui(self) -> None:
        for index, seconds in enumerate(WINDOWS_S):
            self.window_combo.setItemText(index, tr("graphs.window", minutes=f"{seconds / 60:g}") if seconds >= 60
                                          else tr("graphs.window_s", seconds=seconds))
        self.pause_check.setText(tr("graphs.pause"))
        self.export_button.setText(tr("graphs.export"))
        self.hint_label.setText(tr("graphs.hint"))
        self.plots.clear()  # titles are rebuilt in the new language
        self.refresh()
