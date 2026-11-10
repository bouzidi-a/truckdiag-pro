"""Stage 08: VIN validation, diagnostic sessions, strict workflow, scan comparison, measurements, repairs."""

import pytest

from app.protocols.j1939.dm import DmType, decode_dm, encode_dm
from app.services.ecu_discovery import EcuInfo
from app.services.scan_compare import DtcKey, compare_snapshots
from app.services.scan_snapshots import ScanSnapshotService
from app.services.session_service import SessionError, SessionService, outcome_for_range
from app.services.vin import check_digit, validate_vin
from app.services.workflow import WORKFLOW_STEPS, WorkflowError


@pytest.fixture
def service(db, audit):
    return SessionService(db, audit, ScanSnapshotService(db, audit))


def _ecu(sa, dm1=None, dm2=None):
    def dm(items, dm_type):
        return decode_dm(encode_dm((0x04, 0xFF), items), dm_type, sa) if items is not None else None
    return EcuInfo(sa, None, None, {}, 10, 0.0, 0.0, dm(dm1, DmType.DM1), dm(dm2, DmType.DM2))


# --- VIN ---

def test_vin_validation_us_eu_and_errors():
    us = validate_vin("1HGCM82633A004352")  # valid North American VIN
    assert us.valid_format and us.check_digit_ok and us.acceptable and not us.warnings
    eu = validate_vin("VF3ABCDEFGH123456")  # 17 chars, not NA region → no check digit expected
    assert eu.acceptable and eu.check_digit_ok is None
    bad_cd = validate_vin("1HGCM82633A004350")  # wrong check digit → warning, still accepted
    assert bad_cd.acceptable and bad_cd.warnings == ("vin.warn.check_digit",)
    assert validate_vin("SHORT").errors and not validate_vin("SHORT").acceptable
    assert "vin.error.chars" in validate_vin("1HGCM82633A0043I2").errors  # I not allowed
    assert validate_vin(" vf3abcdefgh123456 *").vin == "VF3ABCDEFGH123456"  # normalised
    assert check_digit("1HGCM82633A004352") == "3"


# --- vehicles, technicians ---

def test_vehicle_and_technician_round_trip(service):
    tech = service.add_technician("Ali")
    assert service.add_technician("Ali") == tech  # same name reuses the row
    assert service.technicians() == [(tech, "Ali")]
    vehicle = service.save_vehicle({"vin": "vf3abcdefgh123456", "make": "Renault", "model": "Premium",
                                    "registration": "12-345-16"})
    assert vehicle.vin == "VF3ABCDEFGH123456"
    assert service.find_by_vin("VF3ABCDEFGH123456").id == vehicle.id
    assert [v.id for v in service.vehicles("Premium")] == [vehicle.id]
    with pytest.raises(SessionError):
        service.save_vehicle({"vin": "TOOSHORT"})


# --- strict workflow + gating ---

def _session(service, **fields):
    vehicle = service.save_vehicle({"make": "MAN", "registration": "A"})
    return service.start_session(vehicle.id, **fields)


def test_strict_workflow_order_and_scan_gate(service):
    s = _session(service, complaint="x")
    assert [st.key for st in service.steps(s.id)] == list(WORKFLOW_STEPS)
    assert service.current_step(s.id) == "pre_scan"
    service.complete_step(s.id, "pre_scan")
    service.complete_step(s.id, "battery_voltage")
    with pytest.raises(WorkflowError, match="do 'full_system_scan' before"):
        service.complete_step(s.id, "active_fault_review")
    with pytest.raises(WorkflowError, match="blocked until 'original_scan_saved'"):
        service.complete_step(s.id, "full_system_scan")
    assert not service.can_clear_fault_memory(s.id)
    service.save_original_scan(s.id, [_ecu(0, [(102, 3, 1, 0)])], connection_id="c1")
    assert service.can_clear_fault_memory(s.id)
    service.complete_step(s.id, "full_system_scan", result="issue_found", notes="boost sensor")
    assert service.current_step(s.id) == "active_fault_review"
    done = {st.key: st for st in service.steps(s.id)}["full_system_scan"]
    assert done.status == "done" and done.result == "issue_found" and done.notes == "boost sensor"


def test_post_repair_scan_needs_original_first(service):
    s = _session(service)
    with pytest.raises(SessionError, match="original scan before"):
        service.save_post_repair_scan(s.id, [_ecu(0, [(102, 3, 1, 0)])], connection_id="c1")
    service.save_original_scan(s.id, [_ecu(0, [(102, 3, 1, 0)])], connection_id="c1")
    assert service.save_post_repair_scan(s.id, [_ecu(0)], connection_id="c1").id is not None  # fault cleared


def test_closed_session_rejects_steps(service):
    s = _session(service)
    service.close_session(s.id)
    assert service.get_session(s.id).status == "closed"
    with pytest.raises(SessionError, match="closed"):
        service.complete_step(s.id, "pre_scan")


# --- scan comparison ---

def test_scan_comparison_new_cleared_still_present(service):
    s = _session(service)
    before = service.save_original_scan(s.id, [_ecu(0, [(102, 3, 1, 0), (110, 0, 2, 0)]), _ecu(3, [(177, 0, 1, 0)])],
                                        connection_id="c1")
    after = service.save_post_repair_scan(s.id, [_ecu(0, [(110, 0, 2, 0)]), _ecu(3, [(190, 1, 1, 0)])],
                                          connection_id="c1")
    dm1 = compare_snapshots(before, after)["DM1"]
    assert dm1.cleared == (DtcKey(0, 102, 3), DtcKey(3, 177, 0))  # both gone after the repair
    assert dm1.new == (DtcKey(3, 190, 1),)
    assert dm1.still_present == (DtcKey(0, 110, 0),)
    assert not dm1.unchanged


# --- test plan, measurements, repairs ---

def test_test_plan_from_guidance_and_measurements(service, knowledge):
    s = _session(service)
    guidance = knowledge.guidance(102, 3)
    ids = service.add_test_steps_from_guidance(s.id, guidance.checks_en, spn=102, fmi=3)
    assert len(ids) == len(guidance.checks_en)
    service.add_test_step(s.id, "Free-text extra check")
    steps = service.test_steps(s.id)
    assert steps[0].source_spn == 102 and steps[-1].source_spn is None
    service.set_test_step_outcome(ids[0], "pass", "4.98 V measured")
    assert service.test_steps(s.id)[0].outcome == "pass"

    ok = service.add_measurement(s.id, "5V ref", 4.98, unit="V", expected_min=4.75, expected_max=5.25)
    bad = service.add_measurement(s.id, "ground drop", 1.2, unit="V", expected_max=0.5)
    none = service.add_measurement(s.id, "note", None)
    assert (ok.outcome, bad.outcome, none.outcome) == ("pass", "fail", "inconclusive")
    assert len(service.measurements(s.id)) == 3

    service.add_repair(s.id, "Repaired chafed wire", parts=[{"description": "wire", "quantity": 1}], minutes=45)
    repair = service.repairs(s.id)[0]
    assert repair["minutes"] == 45 and repair["parts"][0]["description"] == "wire"


def test_outcome_for_range():
    assert outcome_for_range(5.0, 4.0, 6.0) == "pass"
    assert outcome_for_range(7.0, 4.0, 6.0) == "fail"
    assert outcome_for_range(3.0, 4.0, None) == "fail"
    assert outcome_for_range(None, 4.0, 6.0) == "inconclusive"
    assert outcome_for_range(5.0, None, None) == "inconclusive"


def test_training_flag_is_set_and_audited(service, db):
    s = _session(service, is_training=True)
    assert service.get_session(s.id).is_training is True
    snapshot = service.save_original_scan(s.id, [_ecu(0)], connection_id="c1")
    from app.models import ScanSnapshot

    with db.session() as session:
        assert session.get(ScanSnapshot, snapshot.id).is_training is True
