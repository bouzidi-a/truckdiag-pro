"""Stage 13 — packaged-app smoke test (spec §17).

Launches the PyInstaller build if it is present and checks that the process starts and keeps running (the main
window opens) before being closed. Skipped when no build exists, so the normal test run is unaffected; it is part
of the release checklist, run after ``pyinstaller packaging/truckdiag.spec``.
"""

import subprocess
import time
from pathlib import Path

import pytest

from app.core.paths import project_root

_EXE = project_root() / "dist" / "TruckDiagPro" / "TruckDiagPro.exe"


@pytest.mark.skipif(not _EXE.exists(), reason="No packaged build (run `pyinstaller packaging/truckdiag.spec` first)")
def test_packaged_exe_launches_and_stays_up(tmp_path):
    env = {"TRUCKDIAG_DATA_DIR": str(tmp_path / "data")}
    proc = subprocess.Popen([str(_EXE)], env={**_os_environ(), **env})
    try:
        time.sleep(8)  # give the main window time to open and the DB to migrate
        assert proc.poll() is None, "the packaged app exited early"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _os_environ() -> dict:
    import os

    return dict(os.environ)
