from dataclasses import replace

import pytest

from app.communication.connectors.cable import AdapterCable, PinMapping, InterfaceSignal, load_cable_seed
from app.communication.connectors.model import SignalClass, Verification, load_connector_seed
from app.communication.connectors.validation import Severity, validate_cable
from app.services.connection_profiles import CatalogError, ProfileData


def test_connector_seed_contains_supported_deutsch_and_safe_placeholders():
    seed = load_connector_seed()
    by_id = {item.connector_id: item for item in seed.connectors}

    assert set(by_id) == {
        "deutsch_9_pin_type_1",
        "deutsch_9_pin_type_2",
        "obd_16_pin_24v",
        "oem_specific",
    }
    for connector_id in ("deutsch_9_pin_type_1", "deutsch_9_pin_type_2"):
        connector = by_id[connector_id]
        assert connector.is_supported
        assert [pin.pin for pin in connector.pin_map] == list("ABCDEFGHJ")
        assert connector.pin("H").signal_class is SignalClass.OEM_DEFINED
        assert connector.pin("J").signal_class is SignalClass.OEM_DEFINED
        assert connector.pin("H").verification is Verification.REQUIRES_OEM_VERIFICATION
        assert connector.pin("J").verification is Verification.REQUIRES_OEM_VERIFICATION
        assert all(pin.source for pin in connector.pin_map)
        assert connector.source

    assert not by_id["obd_16_pin_24v"].is_supported
    obd = by_id["obd_16_pin_24v"]
    assert [pin.pin for pin in obd.pin_map] == [str(number) for number in range(1, 17)]
    assert all(pin.signal_class is SignalClass.UNUSED for pin in obd.pin_map)
    assert all(pin.channel is None and pin.possible_signal is None for pin in obd.pin_map)
    assert all(pin.verification is Verification.REQUIRES_OEM_VERIFICATION for pin in obd.pin_map)
    assert all(pin.source == "Verify with OEM wiring diagram" for pin in obd.pin_map)
    assert not by_id["oem_specific"].is_supported


def test_default_cable_matches_owner_mapping_and_is_valid():
    connector = load_connector_seed().connectors[0]
    cable = load_cable_seed().cables[0]

    assert {(m.interface_pin, m.vehicle_pin) for m in cable.mapping} == {
        ("2", "D"), ("3", "A"), ("7", "C"), ("9", "B")
    }
    assert cable.supplies_interface_power is False
    report = validate_cable(cable, connector)
    assert report.valid
    assert not report.has_danger
    assert "power_pin_needs_check" in {finding.code for finding in report.findings}


def _changed(cable: AdapterCable, *mapping: PinMapping, **changes) -> AdapterCable:
    return cable.model_copy(update={"mapping": tuple(mapping), **changes})


def test_cable_validation_finds_swapped_lines_missing_ground_and_battery_danger():
    connector = load_connector_seed().connectors[0]
    cable = load_cable_seed().cables[0]
    swapped = _changed(
        cable,
        PinMapping(vehicle_pin="C", interface_pin="2", signal=InterfaceSignal.CAN_LOW),
        PinMapping(vehicle_pin="D", interface_pin="7", signal=InterfaceSignal.CAN_HIGH),
        PinMapping(vehicle_pin="B", interface_pin="3", signal=InterfaceSignal.CAN_HIGH),
    )
    report = validate_cable(swapped, connector)
    codes = {finding.code: finding.severity for finding in report.findings}

    assert report.can_swapped
    assert not report.valid
    assert codes["can_swapped"] is Severity.DANGER
    assert codes["can_on_battery_pin"] is Severity.DANGER
    assert codes["missing_ground"] is Severity.WARNING
    assert report.severity_for_pin("C") is Severity.DANGER
    assert report.severity_for_pin("Z") is None
    assert report.findings[0].message_key.startswith("finding.")


def test_oem_channel_needs_acknowledgement_and_power_needs_permission():
    connector = load_connector_seed().connectors[0]
    cable = load_cable_seed().cables[0]
    oem = _changed(
        cable,
        PinMapping(vehicle_pin="H", interface_pin="7", signal=InterfaceSignal.CAN_HIGH),
        PinMapping(vehicle_pin="J", interface_pin="2", signal=InterfaceSignal.CAN_LOW),
        PinMapping(vehicle_pin="A", interface_pin="3", signal=InterfaceSignal.GROUND),
    )
    report = validate_cable(oem, connector, "CAN2")
    assert report.valid
    assert report.requires_acknowledgement
    assert "oem_pin_used" in {finding.code for finding in report.findings}

    powered = cable.model_copy(update={"supplies_interface_power": True})
    assert any(f.code == "power_not_permitted" for f in validate_cable(powered, connector).findings)
    permitted = validate_cable(powered, connector, interface_accepts_24v=True)
    assert permitted.valid
    assert any(f.code == "power_permitted" for f in permitted.findings)


def test_cable_validation_reports_every_unsafe_mapping_shape():
    connectors = {item.connector_id: item for item in load_connector_seed().connectors}
    connector = connectors["deutsch_9_pin_type_1"]
    cable = load_cable_seed().cables[0]
    malformed = _changed(
        cable,
        PinMapping(vehicle_pin="Z", interface_pin="1", signal=InterfaceSignal.OTHER),
        PinMapping(vehicle_pin="C", interface_pin="3", signal=InterfaceSignal.GROUND),
        PinMapping(vehicle_pin="C", interface_pin="4", signal=InterfaceSignal.SHIELD),
        PinMapping(vehicle_pin="B", interface_pin="5", signal=InterfaceSignal.OTHER),
        PinMapping(vehicle_pin="A", interface_pin="6", signal=InterfaceSignal.OTHER),
        PinMapping(vehicle_pin="E", interface_pin="7", signal=InterfaceSignal.CAN_HIGH),
        PinMapping(vehicle_pin="F", interface_pin="8", signal=InterfaceSignal.OTHER),
        PinMapping(vehicle_pin="G", interface_pin="8", signal=InterfaceSignal.OTHER),
        supplies_interface_power=True,
        compatible_connector_ids=("different_connector",),
    )
    report = validate_cable(malformed, connector, "CAN3")
    codes = {finding.code for finding in report.findings}
    assert {
        "cable_not_for_connector", "duplicate_vehicle_pin", "duplicate_interface_pin",
        "unknown_vehicle_pin", "can_on_battery_pin", "battery_positive_misrouted",
        "battery_negative_misrouted", "shield_on_signal", "j1708_not_used",
        "power_flag_without_pin", "missing_ground", "channel_not_on_connector",
    } <= codes

    unsupported = validate_cable(cable, connectors["obd_16_pin_24v"])
    assert "connector_not_supported" in {finding.code for finding in unsupported.findings}

    missing_can = _changed(
        cable,
        PinMapping(vehicle_pin="A", interface_pin="3", signal=InterfaceSignal.GROUND),
    )
    assert "can_missing" in {finding.code for finding in validate_cable(missing_can, connector).findings}


def test_catalog_seed_is_idempotent_and_user_cables_are_protected(catalog):
    assert catalog.load_seed() == {"connectors": 0, "cables": 0}
    assert len(catalog.connectors()) == 4
    preset = catalog.cables()[0]
    copied = catalog.copy_cable(preset.cable_id, "Workshop cable")
    assert copied.user_defined
    assert catalog.cable(copied.cable_id).name == "Workshop cable"
    catalog.delete_user_cable(copied.cable_id)
    with pytest.raises(CatalogError):
        catalog.cable(copied.cable_id)
    with pytest.raises(CatalogError):
        catalog.delete_user_cable(preset.cable_id)


def test_connection_profile_round_trip_and_last_used(context):
    saved = context.profiles.save(ProfileData(
        None, "Main workshop cable", "deutsch_9_pin_type_1", "deutsch_9_to_db9_default",
        "simulator", "CAN1", 250_000,
    ))
    assert saved.id is not None
    assert context.profiles.get(saved.id).bitrate == 250_000
    assert context.profiles.last_used() is None
    context.profiles.mark_used(saved.id)
    assert context.profiles.last_used().id == saved.id
    context.profiles.delete(saved.id)
    assert context.profiles.list() == []
