"""Application logging: rotating log file in the data folder, plus console output in development."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE = "truckdiag.log"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_HANDLER_TAG = "_truckdiag_handler"


def setup_logging(level: str, log_directory: Path, console: bool | None = None) -> Path:
    """Configure the root logger and return the log file path. Safe to call more than once."""
    if console is None:
        console = not getattr(sys, "frozen", False)
    root = logging.getLogger()
    for handler in [h for h in root.handlers if getattr(h, _HANDLER_TAG, False)]:
        root.removeHandler(handler)
        handler.close()

    log_directory.mkdir(parents=True, exist_ok=True)
    log_file = log_directory / LOG_FILE
    formatter = logging.Formatter(_FORMAT)

    file_handler = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    handlers: list[logging.Handler] = [file_handler]
    if console:
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(formatter)
        setattr(handler, _HANDLER_TAG, True)
        root.addHandler(handler)

    root.setLevel(level)
    return log_file


def set_level(level: str) -> None:
    logging.getLogger().setLevel(level)
