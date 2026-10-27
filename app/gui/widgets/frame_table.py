"""Raw CAN frame table model (stage 01, moved here in stage 03)."""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from app.communication.frame import CanFrame
from app.i18n import tr

MAX_TABLE_ROWS = 500
COLUMNS = ("frames.time", "frames.id", "frames.type", "frames.dlc", "frames.data")


class FrameTableModel(QAbstractTableModel):
    """Last ``MAX_TABLE_ROWS`` frames, newest at the bottom, optionally filtered by ID text."""

    def __init__(self) -> None:
        super().__init__()
        self._frames: deque[CanFrame] = deque(maxlen=MAX_TABLE_ROWS)
        self._rows: list[CanFrame] = []
        self._filter = ""
        self._t0: float | None = None

    def add_frames(self, frames: list[CanFrame]) -> None:
        if self._t0 is None and frames:
            self._t0 = frames[0].timestamp
        self._frames.extend(frames)
        self._rebuild()

    def clear(self) -> None:
        self._frames.clear()
        self._t0 = None
        self._rebuild()

    def set_filter(self, text: str) -> None:
        self._filter = text.strip().upper().removeprefix("0X")
        self._rebuild()

    def _rebuild(self) -> None:
        self.beginResetModel()
        self._rows = [f for f in self._frames if not self._filter or self._filter in f.id_text]
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return tr(COLUMNS[section])
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        frame = self._rows[index.row()]
        column = index.column()
        if column == 0:
            return f"{frame.timestamp - (self._t0 or frame.timestamp):.3f}"
        if frame.is_error_frame:
            return (None, "—", tr("frames.type.error"), "—", "—")[column]
        if column == 1:
            return frame.id_text
        if column == 2:
            return tr("frames.type.29bit") if frame.is_extended else tr("frames.type.11bit")
        if column == 3:
            return str(frame.dlc)
        return frame.data_text
