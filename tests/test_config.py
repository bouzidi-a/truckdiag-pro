import json

import pytest
from pydantic import ValidationError

from app.core import paths
from app.core.config import AppSettings, Language, Theme, load_settings, save_settings


def test_defaults():
    settings = AppSettings()
    assert settings.language is Language.EN
    assert settings.theme is Theme.DARK
    assert settings.stale_timeout_s == 3.0
    assert settings.log_level == "INFO"
    assert settings.voltage_thresholds.verification == "requires_oem_verification"
    assert settings.voltage_thresholds.source == "Owner decision D19 (2026-10-26); workshop defaults"


def test_missing_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path / "settings.json") == AppSettings()


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    settings = AppSettings(language="fr", theme="light", stale_timeout_s=5.5, log_level="DEBUG")
    save_settings(settings, path)
    assert load_settings(path) == settings
    assert json.loads(path.read_text(encoding="utf-8"))["language"] == "fr"


@pytest.mark.parametrize(
    "field,value",
    [
        ("language", "de"),
        ("theme", "blue"),
        ("stale_timeout_s", 0.1),
        ("stale_timeout_s", 61),
        ("log_level", "TRACE"),
    ],
)
def test_invalid_values_rejected(field, value):
    with pytest.raises(ValidationError):
        AppSettings(**{field: value})
    with pytest.raises(ValidationError):
        AppSettings().updated(**{field: value})


def test_unknown_field_rejected():
    with pytest.raises(ValidationError):
        AppSettings(colour="red")


def test_broken_file_is_kept_and_defaults_used(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    assert load_settings(path) == AppSettings()
    assert (tmp_path / "settings.json.bad").read_text(encoding="utf-8") == "{not json"
    assert not path.exists()


def test_data_dir_override(data_dir, tmp_path):
    assert data_dir == tmp_path / "data"
    assert data_dir.is_dir()
    assert paths.database_path() == data_dir / "truckdiag.db"
    assert paths.settings_path() == data_dir / "settings.json"
    assert paths.log_dir().is_dir()


def test_default_data_dir_name():
    assert paths.default_data_dir().name == "TruckDiagPro"


def test_migrations_dir_exists():
    assert (paths.migrations_dir() / "env.py").is_file()
