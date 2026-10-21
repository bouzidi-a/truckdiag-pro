"""Application settings, validated with Pydantic and stored as JSON in the data folder."""

from __future__ import annotations

import json
import logging
import os
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

log = logging.getLogger(__name__)


class Language(StrEnum):
    EN = "en"
    FR = "fr"


class Theme(StrEnum):
    DARK = "dark"
    LIGHT = "light"


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, frozen=False)

    language: Language = Language.EN
    theme: Theme = Theme.DARK
    # A live value not received within this time is shown as "stale" (used from stage 06).
    stale_timeout_s: float = Field(default=3.0, ge=0.5, le=60.0)
    log_level: LogLevel = "INFO"

    def updated(self, **changes: Any) -> AppSettings:
        """Return a validated copy with ``changes`` applied (raises ValidationError)."""
        return AppSettings.model_validate({**self.model_dump(), **changes})


def load_settings(path: Path) -> AppSettings:
    """Load settings; a missing file gives defaults, a broken file is kept as ``.bad`` and defaults are used."""
    if not path.exists():
        return AppSettings()
    try:
        return AppSettings.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValidationError, ValueError) as exc:
        backup = path.with_suffix(path.suffix + ".bad")
        os.replace(path, backup)
        log.warning("Invalid settings file %s (%s); kept as %s, using defaults", path, exc, backup)
        return AppSettings()


def save_settings(settings: AppSettings, path: Path) -> None:
    """Write settings atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(settings.model_dump(mode="json"), indent=2), encoding="utf-8")
    os.replace(tmp, path)
