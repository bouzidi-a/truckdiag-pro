"""Stage 10: circuit templates, rule engine, cautious summaries and the service that records a run."""

import pytest

from app.assistants.circuit.engine import FAIL, INCONCLUSIVE, PASS, evaluate
from app.assistants.circuit.loader import CircuitTemplateLibrary, TemplateError, load_template_file, shipped_dir
from app.assistants.circuit.schema import SCHEMA_VERSION, Verification
from app.assistants.circuit.summary import build_summary
from app.services.wording import unsafe_phrases

SHIPPED = {
    "boost_pressure_sensor_3wire",
    "temperature_sensor_2wire_ntc",
    "wheel_speed_sensor_inductive",
    "solenoid_valve",
    "relay",
    "pwm_actuator",
    "can_node",
    "battery_and_ground",
}

BOOST_OK = {"battery_voltage": 27.0, "reference_voltage": 5.0, "ground_drop": 0.02, "signal_voltage": 0.7}


def test_all_templates_load_and_every_numeric_expectation_is_sourced():
    library = CircuitTemplateLibrary()
    assert library.errors == []
    assert {loaded.template.key for loaded in library.all()} == SHIPPED
    for loaded in library.all():
        template = loaded.template
        assert template.schema_version == SCHEMA_VERSION
        assert template.steps  # a template always has steps
        for fact in template.sourced_facts():
            assert fact.source.strip(), f"{template.key}: a fact has no source"
            assert isinstance(fact.verification, Verification)
        for spec in template.measurements():
            assert spec.unit
            assert spec.expected.value.min is not None or spec.expected.value.max is not None


def test_shipped_summaries_and_conclusions_never_say_defective():
    for loaded in CircuitTemplateLibrary().all():
        for text in loaded.template.safe_texts():
            assert unsafe_phrases(text) == (), f"{loaded.template.key}: {text}"


def test_invalid_yaml_and_schema_errors_name_the_file(tmp_path):
    bad = tmp_path / "broken.yaml"
    bad.write_text("key: [unclosed\n", encoding="utf-8")
    with pytest.raises(TemplateError, match="broken.yaml: not valid YAML"):
        load_template_file(bad)
    wrong = tmp_path / "wrong.yaml"
    wrong.write_text("schema_version: 1\nkey: x\n", encoding="utf-8")  # missing required sections
    with pytest.raises(TemplateError, match="wrong.yaml:"):
        load_template_file(wrong)
    with pytest.raises(TemplateError, match="missing.yaml: cannot read"):
        load_template_file(tmp_path / "missing.yaml")


def test_schema_rejects_rule_pointing_at_unknown_measurement(tmp_path):
    text = (shipped_dir() / "relay.yaml").read_text(encoding="utf-8").replace(
        "measurement: coil_resistance", "measurement: does_not_exist", 1)
    path = tmp_path / "relay.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(TemplateError, match="unknown measurement"):
        load_template_file(path)


def test_engine_pass_fail_inconclusive_boundaries():
    template = CircuitTemplateLibrary().get("boost_pressure_sensor_3wire").template
    assert evaluate(template, BOOST_OK).result == PASS
    # A missing reading is inconclusive, never a pass.
    missing = dict(BOOST_OK, reference_voltage=None)
    evaluation = evaluate(template, missing)
    assert evaluation.result == INCONCLUSIVE and "reference_voltage" in evaluation.missing
    # Exactly on the min boundary is a pass; just below is a fail.
    assert evaluate(template, dict(BOOST_OK, reference_voltage=4.75)).result == PASS
    assert evaluate(template, dict(BOOST_OK, reference_voltage=4.74)).result == FAIL


def test_boost_example_three_cases_match_the_expected_rules():
    template = CircuitTemplateLibrary().get("boost_pressure_sensor_3wire").template
    cases = {
        "reference_low": dict(BOOST_OK, reference_voltage=0.2),
        "ground_drop_high": dict(BOOST_OK, ground_drop=0.6),
        "signal_shorted_supply": dict(BOOST_OK, signal_voltage=4.9),
    }
    for expected_rule, measured in cases.items():
        evaluation = evaluate(template, measured)
        assert evaluation.result == FAIL
        assert evaluation.matched_rules == (expected_rule,), expected_rule
        for language in ("en", "fr"):
            summary = build_summary(template, evaluation, language)
            assert summary and unsafe_phrases(summary) == ()


def test_summary_pass_and_incomplete_text():
    template = CircuitTemplateLibrary().get("boost_pressure_sensor_3wire").template
    ok = build_summary(template, evaluate(template, BOOST_OK), "en")
    assert "within the expected ranges" in ok
    incomplete = build_summary(template, evaluate(template, dict(BOOST_OK, signal_voltage=None)), "en")
    assert "still needed" in incomplete and "Signal voltage" in incomplete


def test_fail_with_no_specific_rule_uses_the_neutral_fallback():
    template = CircuitTemplateLibrary().get("boost_pressure_sensor_3wire").template
    # battery_voltage has no rule; a low battery reading should still produce a cautious, non-accusatory line.
    evaluation = evaluate(template, dict(BOOST_OK, battery_voltage=10.0))
    assert evaluation.result == FAIL and evaluation.matched_rules == ()
    summary = build_summary(template, evaluation, "en")
    assert "outside the expected range" in summary and unsafe_phrases(summary) == ()


def test_templates_for_spn():
    library = CircuitTemplateLibrary()
    keys = {loaded.template.key for loaded in library.for_spn(102)}
    assert "boost_pressure_sensor_3wire" in keys
    assert library.for_spn(999999) == []


# --- service: records a run into the session's test plan ---


def _open_session(context):
    vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander"})
    return context.sessions.start_session(vehicle.id).id


def test_service_run_records_summary_measurements_and_circuit_test(context, audit):
    session_id = _open_session(context)
    result = context.circuits.run(session_id, "boost_pressure_sensor_3wire",
                                  dict(BOOST_OK, reference_voltage=0.2))
    assert result.result == FAIL
    assert "reference circuit may be open" in result.summary

    # One test step, outcome fail, carrying the SPN; four measurements recorded.
    steps = context.sessions.test_steps(session_id)
    assert len(steps) == 1 and steps[0].outcome == FAIL and steps[0].source_spn == 102
    measurements = {m.name: m for m in context.sessions.measurements(session_id)}
    assert "5 V reference at the sensor connector" in measurements
    assert measurements["5 V reference at the sensor connector"].outcome == FAIL
    # A within-range reading is a pass.
    assert measurements["Ground voltage drop"].outcome == PASS

    tests = context.circuits.circuit_tests(session_id)
    assert len(tests) == 1 and tests[0].template_key == "boost_pressure_sensor_3wire"
    assert tests[0].result == FAIL and tests[0].summary == result.summary
    actions = [e.action for e in audit.recent(category="user_action")]
    assert "circuit_test_recorded" in actions


def test_service_run_rejects_unknown_template_and_closed_session(context):
    session_id = _open_session(context)
    with pytest.raises(Exception, match="Unknown circuit template"):
        context.circuits.run(session_id, "no_such_template", BOOST_OK)
    context.sessions.close_session(session_id)
    with pytest.raises(Exception, match="closed"):
        context.circuits.run(session_id, "boost_pressure_sensor_3wire", BOOST_OK)


def test_user_template_overrides_shipped(tmp_path):
    user = tmp_path / "circuit_templates"
    user.mkdir()
    text = (shipped_dir() / "relay.yaml").read_text(encoding="utf-8").replace(
        "component_en: Relay — coil and switched contact", "component_en: Relay (mine)", 1)
    (user / "relay.yaml").write_text(text, encoding="utf-8")
    library = CircuitTemplateLibrary(data_dir=tmp_path)
    loaded = library.get("relay")
    assert loaded.is_user and loaded.template.component_en == "Relay (mine)"
