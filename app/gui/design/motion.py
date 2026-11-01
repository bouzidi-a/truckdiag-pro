"""Motion helpers: short, calm transitions (fade + small rise) used when a page appears."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

from app.gui.design import tokens as tk


def fade_in(widget: QWidget, duration_ms: int = tk.MOTION_MEDIUM_MS) -> QParallelAnimationGroup:
    """Fade ``widget`` in. The opacity effect is removed at the end (it would slow down busy tables)."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    opacity = QPropertyAnimation(effect, b"opacity", widget)
    opacity.setDuration(duration_ms)
    opacity.setStartValue(0.0)
    opacity.setEndValue(1.0)
    opacity.setEasingCurve(QEasingCurve.Type.OutCubic)
    group = QParallelAnimationGroup(widget)
    group.addAnimation(opacity)
    group.finished.connect(lambda: widget.setGraphicsEffect(None))
    group.start(QParallelAnimationGroup.DeletionPolicy.DeleteWhenStopped)
    return group
