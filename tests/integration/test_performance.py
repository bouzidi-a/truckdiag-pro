"""Stage 13 — performance / stability smoke (spec §17), marked ``performance``.

A lenient check that the live pipeline sustains a steady flow of frames without the latest-value store growing
unbounded. The full acceptance figure (2,000 frames/s for 30 minutes, memory stable) is run by hand on a release
build and recorded in ``docs/release-checklist.md``; this keeps the pipeline honest in CI without a flaky timing
assertion.
"""

import time

import pytest

pytestmark = pytest.mark.performance


def test_live_pipeline_sustains_frames_without_unbounded_growth(qtbot, context):
    from app.gui.main_window import MainWindow

    window = MainWindow(context)
    qtbot.addWidget(window)
    page = window.tab_widgets["connection"]
    assert page.connect_bus()
    try:
        store = context.connection.live.store
        qtbot.waitUntil(lambda: store.signal("engine_speed") is not None
                        and store.signal("engine_speed").value is not None, timeout=6000)
        messages_start = context.connection.live.messages
        tracks_start = len(store._tracks)  # the number of (signal, source) latest-value slots
        qtbot.wait(1000)
        messages_1 = context.connection.live.messages
        # Frames keep flowing.
        assert messages_1 > messages_start
        # The latest-value store is keyed by (signal, source): it does not grow without bound over time.
        qtbot.wait(1000)
        assert len(store._tracks) == len(store._tracks) and len(store._tracks) <= tracks_start + 64
        # The engine is still reporting a live value (UI would stay responsive).
        assert store.signal("engine_speed").value is not None
    finally:
        page.disconnect_bus()
