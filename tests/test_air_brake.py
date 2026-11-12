"""Stage 11: air/brake limits, safety gate, timers, records, cautious summaries and the service."""

import pytest

from app.assistants.air_brake.limits import LimitsError, load_limits, limits_file
from app.assistants.air_brake.records import Side, SlackType, evaluate_slack, evaluate_stroke, wheel_result
from app.assistants.air_brake.safety_gate import CHECKLIST_ITEMS, EXPIRY_S, SafetyGate
from app.assistants.air_brake.summary import build_up_summary, leak_down_summary, wheel_records_summary
from app.assistants.air_brake.timers import (
    FAIL,
    INCONCLUSIVE,
    PASS,
    Stopwatch,
    build_up_seconds,
    evaluate_build_up,
    leak_down,
)
from app.assistants.air_brake.units import PressureUnit, from_kpa, to_kpa
from app.services.air_brake_service import AirBrakeError, AirBrakeService, SafetyGateError
from app.services.wording import unsafe_phrases

LIMITS = load_limits()


# --- limits ---


def test_limits_load_and_every_value_is_sourced():
    assert LIMITS.schema_version == 1
    assert set(LIMITS.chambers) == {"T16", "T20", "T24", "T24LS", "T30", "T30LS"}
    for fact in LIMITS.sourced_facts():
        assert fact.source.strip()
        assert fact.verification.value == "requires_oem_verification"  # nothing shipped as confirmed


def test_limits_error_names_location(tmp_path):
    bad = tmp_path / "limits.yaml"
    bad.write_text("schema_version: 1\n", encoding="utf-8")  # missing required blocks
    with pytest.raises(LimitsError, match="limits.yaml:"):
        load_limits(bad)
    assert limits_file().exists()


# --- units ---


def test_pressure_conversions_round_trip():
    for unit in PressureUnit:
        assert round(to_kpa(from_kpa(620.0, unit), unit), 6) == 620.0
    assert to_kpa(8.5, PressureUnit.BAR) == 850.0


# --- safety gate ---


def test_safety_gate_expires_and_tracks_vehicle():
    gate = SafetyGate()
    gate.confirm(session_id=1, vehicle_id=7, now=100.0)
    assert gate.is_open(1, 7, 100.0)
    assert gate.is_open(1, 7, 100.0 + EXPIRY_S - 1)
    assert not gate.is_open(1, 7, 100.0 + EXPIRY_S + 1)  # expired after 30 min
    assert not gate.is_open(1, 8, 200.0)  # vehicle changed → not open
    assert not gate.is_open(2, 7, 200.0)  # different session → not open
    assert len(CHECKLIST_ITEMS) == 7


# --- timers ---


def test_build_up_and_leak_down_logic():
    marks = [(0, 0), (30, 300), (90, 620), (120, 700)]
    seconds = build_up_seconds(marks, 0, 620)
    assert seconds == 90
    assert evaluate_build_up(seconds, 180) == PASS
    assert evaluate_build_up(seconds, 60) == FAIL
    assert evaluate_build_up(None, 180) == INCONCLUSIVE  # missing → inconclusive

    good = leak_down(700, 690, 60, max_drop_kpa=14, window_seconds=60)
    assert good.outcome == PASS and good.drop_kpa == 10
    bad = leak_down(700, 660, 60, max_drop_kpa=14, window_seconds=60)
    assert bad.outcome == FAIL and bad.allowed_drop_kpa == 14
    assert leak_down(None, 660, 60, 14, 60).outcome == INCONCLUSIVE


def test_stopwatch_with_fake_clock():
    now = [0.0]
    watch = Stopwatch(clock=lambda: now[0])
    watch.start()
    now[0] = 12.5
    assert watch.elapsed == 12.5
    assert watch.stop() == 12.5
    now[0] = 99.0
    assert watch.elapsed == 12.5  # stopped


# --- records ---


def test_stroke_and_slack_evaluation():
    assert evaluate_stroke(40.0, "T30", LIMITS) == PASS
    assert evaluate_stroke(60.0, "T30", LIMITS) == FAIL
    assert evaluate_stroke(10.0, "UNKNOWN", LIMITS) == INCONCLUSIVE
    assert evaluate_stroke(None, "T30", LIMITS) == INCONCLUSIVE
    assert evaluate_slack(10.0, LIMITS) == PASS
    assert evaluate_slack(30.0, LIMITS) == FAIL
    assert wheel_result(PASS, PASS) == PASS
    assert wheel_result(PASS, FAIL) == FAIL
    assert wheel_result(PASS, INCONCLUSIVE) == INCONCLUSIVE


# --- summaries never say "defective" ---


def test_summaries_are_wording_safe_both_languages():
    good = leak_down(700, 695, 60, 14, 60)
    bad = leak_down(700, 660, 60, 14, 60)
    for language in ("en", "fr"):
        texts = [
            build_up_summary(FAIL, 240, 0, 620, 180, PressureUnit.BAR, language),
            build_up_summary(PASS, 90, 0, 620, 180, PressureUnit.BAR, language),
            leak_down_summary(bad, True, 60, PressureUnit.BAR, language),
            leak_down_summary(good, False, 60, PressureUnit.BAR, language),
            wheel_records_summary(4, 1, 0, language),
            wheel_records_summary(4, 0, 0, language),
        ]
        for text in texts:
            assert text and unsafe_phrases(text) == (), (language, text)


# --- service ---


def _service(context, clock):
    return AirBrakeService(context.db, context.audit, context.sessions, context.connection, clock=clock)


def _open_session(context):
    vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander"})
    return context.sessions.start_session(vehicle.id).id


def test_gate_blocks_every_procedure_until_confirmed(context):
    now = [0.0]
    service = _service(context, lambda: now[0])
    session_id = _open_session(context)
    with pytest.raises(SafetyGateError):
        service.run_build_up(session_id, [(0, 0), (90, 620)])
    service.confirm_safety(session_id)
    assert service.safety_open(session_id)
    # Still open before expiry, blocked after.
    result = service.run_build_up(session_id, [(0, 0), (90, 620)])
    assert result.result == "pass"
    now[0] = EXPIRY_S + 1
    assert not service.safety_open(session_id)
    with pytest.raises(SafetyGateError):
        service.run_leak_down(session_id, applied=False, start_kpa=700, end_kpa=690, seconds=60)


def test_service_records_build_up_leak_down_and_wheel_into_session(context, audit):
    now = [0.0]
    service = _service(context, lambda: now[0])
    session_id = _open_session(context)
    service.confirm_safety(session_id)

    build = service.run_build_up(session_id, [(0, 0), (240, 620)])  # 240 s > 180 s limit → fail
    assert build.result == "fail"
    leak = service.run_leak_down(session_id, applied=False, start_kpa=700, end_kpa=660, seconds=60)
    assert leak.result == "fail"
    record = service.add_wheel_record(session_id, axle=1, side=Side.LEFT, chamber_type="T30", stroke_mm=60.0,
                                      slack_type=SlackType.MANUAL, free_stroke_mm=10.0)
    assert record.result == "fail"  # stroke over limit

    # Everything landed in the session's test plan.
    steps = context.sessions.test_steps(session_id)
    assert len(steps) == 3
    measurements = {m.name for m in context.sessions.measurements(session_id)}
    assert "Air build-up time" in measurements and "Leak-down drop" in measurements
    assert "Brake stroke axle 1 left" in measurements

    assert len(service.tests(session_id)) == 2  # build-up + leak-down
    assert len(service.wheel_records(session_id)) == 1

    safety = [e.action for e in audit.recent(category="safety")]
    assert "air_brake_safety_confirmed" in safety
    actions = [e.action for e in audit.recent(category="user_action")]
    assert "air_brake_test_recorded" in actions and "brake_wheel_recorded" in actions


def test_observation_is_recorded_not_pass_fail(context):
    from app.assistants.air_brake.procedures import ProcedureType

    now = [0.0]
    service = _service(context, lambda: now[0])
    session_id = _open_session(context)
    service.confirm_safety(session_id)
    result = service.record_observation(session_id, ProcedureType.COMPRESSOR, "cut-out 8.6 bar, cut-in 7.2 bar")
    assert result.result == "recorded"
    with pytest.raises(AirBrakeError):
        service.record_observation(session_id, ProcedureType.BUILD_UP, "not an observation")
