"""File-system locations used by the application.

User data (settings, database, logs, recordings) lives in the per-user data folder:
``%LOCALAPPDATA%\\TruckDiagPro`` on Windows. Set ``TRUCKDIAG_DATA_DIR`` to use another folder
(tests and development do this).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from platformdirs import user_data_dir

APP_DIR_NAME = "TruckDiagPro"
DATA_DIR_ENV = "TRUCKDIAG_DATA_DIR"

DATABASE_FILE = "truckdiag.db"
SETTINGS_FILE = "settings.json"
LOG_DIR = "logs"


def project_root() -> Path:
    """Folder that contains the ``app`` package and the ``migrations`` folder."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def default_data_dir() -> Path:
    """Per-user data folder, without creating it."""
    return Path(user_data_dir(APP_DIR_NAME, appauthor=False, roaming=False))


def data_dir() -> Path:
    """Data folder in use (``TRUCKDIAG_DATA_DIR`` wins), created if missing."""
    override = os.environ.get(DATA_DIR_ENV)
    path = Path(override) if override else default_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path(base: Path | None = None) -> Path:
    return (base or data_dir()) / DATABASE_FILE


def settings_path(base: Path | None = None) -> Path:
    return (base or data_dir()) / SETTINGS_FILE


def log_dir(base: Path | None = None) -> Path:
    path = (base or data_dir()) / LOG_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def migrations_dir() -> Path:
    return project_root() / "migrations"
