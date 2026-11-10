"""Stage 09: vehicle-profile schema, shipped profiles, loader errors, matcher, DB sync, ECU comparison."""

from pathlib import Path

import pytest

from app.communication.connectors.cable import load_cable_seed
from app.communication.connectors.model import load_connector_seed
from app.profiles.loader import ProfileError, ProfileLibrary, load_profile_file, shipped_dir
from app.profiles.matcher import best, suggest
from app.profiles.schema import SCHEMA_VERSION, Verification
from app.services.profile_service import ProfileService

SHIPPED = {"renault_premium_lander", "man_tga", "man_tgs", "volvo_fh"}


def test_all_shipped_profiles_load_and_every_fact_is_sourced():
    library = ProfileLibrary()
    assert library.errors == []
    assert {loaded.profile.key for loaded in library.all()} == SHIPPED
    for loaded in library.all():
        profile = loaded.profile
        assert profile.schema_version == SCHEMA_VERSION
        for fact in profile.sourced_facts():
            assert fact.source.strip(), f"{profile.key}: a fact has no source"
            assert isinstance(fact.verification, Verification)
        # No invented OEM data: any fact with content and no public source is flagged for verification.
        for ecu in profile.ecus:
            assert ecu.name_en and ecu.name_fr


def test_renault_is_the_complete_example():
    profile = ProfileLibrary().get("renault_premium_lander").profile
    assert profile.brand == "Renault" and len(profile.ecus) >= 7
    assert any("DXi" in e.value for e in profile.engine_families)
    assert {w.key for w in profile.workflows} == {"low_power", "no_start", "air_pressure"}
    assert "engine_speed" in profile.live_parameters
    # Connector facts are not invented: they ship as "verify with OEM wiring diagram".
    assert profile.connector.connector_id.verification is Verification.REQUIRES_OEM_VERIFICATION
    assert profile.connector.location.needs_verification


def test_connector_cable_references_are_valid_or_unset():
    connector_ids = {c.connector_id for c in load_connector_seed().connectors}
    cable_ids = {c.cable_id for c in load_cable_seed().cables}
    for loaded in ProfileLibrary().all():
        connector = loaded.profile.connector
        if connector.connector_id.value is not None:
            assert connector.connector_id.value in connector_ids, loaded.profile.key
        for cable_id in connector.adapter_cable_ids.value:
            assert cable_id in cable_ids, loaded.profile.key


def test_invalid_yaml_and_schema_errors_name_the_file(tmp_path):
    bad_yaml = tmp_path / "broken.yaml"
    bad_yaml.write_text("key: [unclosed\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="broken.yaml: not valid YAML"):
        load_profile_file(bad_yaml)
    wrong = tmp_path / "wrong.yaml"
    wrong.write_text("schema_version: 1\nkey: x\n", encoding="utf-8")  # missing required sections
    with pytest.raises(ProfileError, match="wrong.yaml:"):
        load_profile_file(wrong)


def test_matcher_suggests_by_vin_make_and_model():
    library = ProfileLibrary()
    by_make_model = suggest(library, make="Renault", model="Premium Lander 440")
    assert by_make_model[0].key == "renault_premium_lander" and by_make_model[0].reason == "make_model"
    assert best(library, make="MAN", model="TGS 26.440").profile.key == "man_tgs"
    assert best(library, make="Volvo", model="FH16") .profile.key == "volvo_fh"
    assert best(library, make="Scania", model="R450") is None  # no Scania profile shipped


def test_user_profile_overrides_shipped(tmp_path):
    user_dir = tmp_path / "profiles"
    user_dir.mkdir()
    shipped = load_profile_file(shipped_dir() / "man_tga.yaml")
    text = (shipped_dir() / "man_tga.yaml").read_text(encoding="utf-8").replace("model_family: TGA", "model_family: TGA (mine)")
    (user_dir / "man_tga.yaml").write_text(text, encoding="utf-8")
    library = ProfileLibrary(data_dir=tmp_path)
    assert library.get("man_tga").is_user and library.get("man_tga").profile.model_family == "TGA (mine)"


def test_profile_service_sync_link_and_ecu_comparison(db, audit):
    service = ProfileService(db, audit, ProfileLibrary())
    assert service.profile_id("renault_premium_lander") is not None
    # ids are stable across reloads (upsert by key)
    first_id = service.profile_id("renault_premium_lander")
    service.reload()
    assert service.profile_id("renault_premium_lander") == first_id

    from app.services.session_service import SessionService
    from app.services.scan_snapshots import ScanSnapshotService

    sessions = SessionService(db, audit, ScanSnapshotService(db, audit))
    vehicle = sessions.save_vehicle({"make": "Renault", "model": "Premium Lander"})
    service.set_vehicle_profile(vehicle.id, "renault_premium_lander")
    assert service.profile_for_vehicle(vehicle.id).key == "renault_premium_lander"

    profile = service.profile("renault_premium_lander")
    # Found: engine 0x00, EBS 0x0B present; transmission 0x03 (optional) and others missing; 0x45 unexpected.
    comparison = service.compare_ecus(profile, {0x00, 0x0B, 0x45})
    present = {e.expected_sa.value for e in comparison.expected_found}
    assert present == {0x00, 0x0B}
    assert 0x45 in comparison.unexpected
    assert all(e.expected_sa.value not in {0x00, 0x0B} for e in comparison.missing + comparison.missing_optional)
    actions = [e.action for e in audit.recent(category="user_action")]
    assert "vehicle_profile_set" in actions


def test_cli_validate(capsys):
    from app.profiles.__main__ import main

    assert main(["validate", str(shipped_dir() / "volvo_fh.yaml")]) == 0
    assert "OK" in capsys.readouterr().out
    assert main(["validate", str(Path("does-not-exist.yaml"))]) == 1
