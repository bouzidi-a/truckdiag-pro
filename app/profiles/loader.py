"""Load and validate vehicle profiles (stage 09).

Shipped profiles live in ``profiles/*.yaml`` next to the app; the user's own copies live in the data folder under
``profiles/``. A user profile with the same ``key`` overrides the shipped one (the user copies a shipped profile
and edits the copy; shipped files are never edited in place). YAML is loaded with the safe loader — profiles are
data, never code.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.core.paths import project_root
from app.profiles.schema import VehicleProfile

log = logging.getLogger(__name__)

SHIPPED_DIR = project_root() / "profiles"
USER_SUBDIR = "profiles"


class ProfileError(ValueError):
    """A profile file is invalid; the message names the file and the problem."""


@dataclass(frozen=True)
class LoadedProfile:
    profile: VehicleProfile
    path: Path
    is_user: bool


def load_profile_file(path: Path) -> VehicleProfile:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProfileError(f"{path.name}: cannot read the file — {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ProfileError(f"{path.name}: not valid YAML — {exc}") from exc
    if not isinstance(data, dict):
        raise ProfileError(f"{path.name}: the top level must be a mapping")
    try:
        return VehicleProfile.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = " → ".join(str(p) for p in first["loc"]) or "(root)"
        raise ProfileError(f"{path.name}: {location}: {first['msg']}") from exc


def shipped_dir() -> Path:
    return SHIPPED_DIR


def user_dir(data_dir: Path) -> Path:
    path = data_dir / USER_SUBDIR
    path.mkdir(parents=True, exist_ok=True)
    return path


class ProfileLibrary:
    """All profiles the app knows: shipped, then user copies (a user key overrides the shipped one)."""

    def __init__(self, data_dir: Path | None = None, shipped: Path | None = None) -> None:
        self._data_dir = data_dir
        self._shipped = shipped or shipped_dir()
        self._profiles: dict[str, LoadedProfile] = {}
        self.errors: list[str] = []
        self.reload()

    def reload(self) -> None:
        self._profiles = {}
        self.errors = []
        for path in sorted(self._shipped.glob("*.yaml")):
            self._add(path, is_user=False)
        if self._data_dir is not None:
            for path in sorted(user_dir(self._data_dir).glob("*.yaml")):
                self._add(path, is_user=True)  # user profiles added last → override shipped

    def _add(self, path: Path, is_user: bool) -> None:
        try:
            profile = load_profile_file(path)
        except ProfileError as exc:
            self.errors.append(str(exc))
            log.warning("Skipping profile %s: %s", path.name, exc)
            return
        self._profiles[profile.key] = LoadedProfile(profile, path, is_user)

    def all(self) -> list[LoadedProfile]:
        return sorted(self._profiles.values(), key=lambda p: (p.profile.brand, p.profile.model_family))

    def get(self, key: str) -> LoadedProfile | None:
        return self._profiles.get(key)

    @property
    def keys(self) -> list[str]:
        return sorted(self._profiles)
