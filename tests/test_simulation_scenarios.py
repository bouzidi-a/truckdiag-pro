"""Stage 05: scenario files, signal models, encoding, fault injection, deterministic replay, runner speed."""

import pytest

from app.protocols.j1939.constants import PGN_DM1
from app.protocols.j1939.dm import DmType, decode_dm
from app.protocols.j1939.identifier import J1939Id

parse_id = J1939Id.parse
from app.simulation.encoding import ENCODINGS, PGN_EEC1, PGN_ET1, SpecialValue, decode_signal, encode_pgn
from app.simulation.runner import ScenarioEngine, ScenarioRunner
from app.simulation.scenario import Scenario, ScenarioError, load_scenario, load_scenarios
from app.simulation.signals import SignalSet

STARTERS = {
    "s01_healthy_truck", "s02_boost_sensor_shorted_high", "s03_low_battery_no_start", "s04_ebs_wheel_speed_open",
    "s05_air_pressure_slow", "s06_ecu_communication_loss",
}


def _scenario(scenario_id="s01_healthy_truck") -> Scenario:
    return {s.scenario_id: s for s in load_scenarios()}[scenario_id]


def _run(engine: ScenarioEngine, until: float, start: float = 0.0, step: float = 0.05):
    frames, t = [], start
    while t <= until + 1e-9:
        frames.extend(engine.step(round(t, 3)))
        t += step
    return frames


def _from(frames, address):
    return [f for f in frames if f.arbitration_id is not None and parse_id(f.arbitration_id).sa == address]


def _pgn_frames(frames, address, pgn):
    return [f for f in _from(frames, address) if parse_id(f.arbitration_id).pgn == pgn]


def _last_dm1(frames, address):
    single = [f for f in _pgn_frames(frames, address, PGN_DM1)]
    return decode_dm(single[-1].data, DmType.DM1, address) if single else None


# --- files ---

def test_all_starter_scenarios_load_and_are_bilingual():
    scenarios = load_scenarios()
    assert {s.scenario_id for s in scenarios} == STARTERS
    for scenario in scenarios:
        assert scenario.title.en and scenario.title.fr and scenario.expected_findings
        assert {e.address for e in scenario.ecus} == {0x00, 0x03, 0x0B, 0x21, 0x30}
        air = scenario.ecu("air")
        assert "requires OEM verification" in air.address_source  # not a preferred address


def test_invalid_scenario_rejected_with_clear_error(tmp_path):
    path = tmp_path / "broken.yaml"
    path.write_text(
        "scenario_id: broken\nversion: 1\ntitle: {en: a, fr: b}\ndescription: {en: a, fr: b}\n"
        "truck: {en: a, fr: b}\nobjectives: [{en: a, fr: b}]\nexpected_findings: [{en: a, fr: b}]\n"
        "ecus: [{key: engine, address: 0, address_source: x, function: 0, identity_number: 1}]\n"
        "timeline: [{at_s: 1, injection: {type: communication_failure, ecu: gearbox}}]\n",
        encoding="utf-8",
    )
    with pytest.raises(ScenarioError, match="(?s)broken.yaml.*unknown ECU 'gearbox'"):
        load_scenario(path)
    path.write_text("scenario_id: [not, valid\n", encoding="utf-8")
    with pytest.raises(ScenarioError, match="broken.yaml"):
        load_scenario(path)


# --- encoding and signals ---

def test_encoding_round_trip_and_special_values():
    data = encode_pgn(PGN_EEC1, {"engine_speed": 650.0, "engine_torque": 10.0})
    assert decode_signal("engine_speed", data) == 650.0
    assert decode_signal("engine_torque", data) == 10.0
    assert data[0] == 0xFF  # unused bytes stay "not available"
    error = encode_pgn(PGN_ET1, {"coolant_temp": SpecialValue.ERROR})
    assert decode_signal("coolant_temp", error) is SpecialValue.ERROR
    assert decode_signal("coolant_temp", encode_pgn(PGN_ET1, {})) is SpecialValue.NOT_AVAILABLE
    assert all(e.verification == "requires_oem_verification" and e.source for e in ENCODINGS.values())
    assert len(ENCODINGS) == 14  # stage 06 shares the table with the live decoder


def test_signal_models():
    signals = SignalSet(_models(), seed=3)
    values = signals.evaluate(7.0)
    assert values["c"] == 5 and values["r"] == 5.0 and values["s"] == 2 and values["f"] == 11.0
    assert 49 <= signals.evaluate(9.0)["w"] <= 51
    assert signals.evaluate(1.0)["n"] == pytest.approx(1.0)
    with pytest.raises(ValueError, match="cycle"):
        SignalSet(_models({"a": ("follow", "b"), "b": ("follow", "a")}))


def _models(follow=None):
    from pydantic import TypeAdapter

    from app.simulation.signals import SignalModel

    adapter = TypeAdapter(SignalModel)
    if follow:
        return {name: adapter.validate_python({"kind": kind, "source": source}) for name, (kind, source) in follow.items()}
    raw = {
        "c": {"kind": "constant", "value": 5},
        "r": {"kind": "ramp", "start": 0, "end": 10, "duration_s": 10, "delay_s": 2},
        "s": {"kind": "step", "before": 1, "after": 2, "at_s": 3},
        "f": {"kind": "follow", "source": "r", "factor": 2, "offset": 1},
        "w": {"kind": "random_walk", "start": 50, "step": 100, "minimum": 49, "maximum": 51},
        "n": {"kind": "sine", "mean": 0, "amplitude": 1, "period_s": 4},
    }
    return {name: adapter.validate_python(value) for name, value in raw.items()}


# --- injections ---

def test_healthy_truck_broadcasts_all_ecus_and_signals():
    engine = ScenarioEngine(_scenario())
    frames = _run(engine, 3.0)
    assert {parse_id(f.arbitration_id).sa for f in frames} == {0x00, 0x03, 0x0B, 0x21, 0x30}
    eec1 = _pgn_frames(frames, 0x00, PGN_EEC1)
    assert 140 <= len(eec1) <= 160  # every 20 ms
    assert 630 <= decode_signal("engine_speed", eec1[-1].data) <= 670
    dm1 = _last_dm1(frames, 0x00)
    assert dm1 is not None and dm1.dtcs == ()


def test_dtc_events_add_move_and_count():
    engine = ScenarioEngine(_scenario())
    _run(engine, 1.0)
    engine.inject({"type": "add_dtc", "ecu": "engine", "dtc": {"spn": 110, "fmi": 0}}, 1.0)
    frames = _run(engine, 3.0, start=1.05)
    dm1 = _last_dm1(frames, 0x00)
    assert [(d.spn, d.fmi) for d in dm1.dtcs] == [(110, 0)] and dm1.lamps.lit() == ["amber_warning"]
    engine.inject({"type": "increment_oc", "ecu": "engine", "spn": 110, "fmi": 0}, 3.0)
    assert engine._runtime("engine").ecu.config.dm1[0].oc == 2
    engine.inject({"type": "make_previously_active", "ecu": "engine", "spn": 110, "fmi": 0}, 3.0)
    config = engine._runtime("engine").ecu.config
    assert config.dm1 == [] and [(d.spn, d.fmi) for d in config.dm2] == [(110, 0)]


def test_electrical_faults_set_error_value_and_dtc_then_previous():
    engine = ScenarioEngine(_scenario("s02_boost_sensor_shorted_high"))
    before = _run(engine, 5.0)
    assert decode_signal("intake_manifold_pressure", _pgn_frames(before, 0x00, 65270)[-1].data) == 6.0
    after = _run(engine, 10.0, start=5.05)
    assert decode_signal("intake_manifold_pressure", _pgn_frames(after, 0x00, 65270)[-1].data) is SpecialValue.ERROR
    assert [(d.spn, d.fmi) for d in _last_dm1(after, 0x00).dtcs] == [(102, 3)]
    (entry,) = engine.injections.values()
    engine.remove(entry.id, 10.0)
    config = engine._runtime("engine").ecu.config
    assert config.dm1 == [] and (config.dm2[0].spn, config.dm2[0].fmi) == (102, 3)


def test_out_of_range_and_short_to_ground_values():
    engine = ScenarioEngine(_scenario())
    engine.inject({"type": "out_of_range", "signal": "coolant_temp", "value": 130}, 0.0)
    engine.inject({"type": "short_to_ground", "signal": "oil_pressure", "ecu": "engine", "reading": "not_available"}, 0.0)
    frames = _run(engine, 1.5)
    assert decode_signal("coolant_temp", _pgn_frames(frames, 0x00, PGN_ET1)[-1].data) == 130.0
    assert decode_signal("oil_pressure", _pgn_frames(frames, 0x00, 65263)[-1].data) is SpecialValue.NOT_AVAILABLE


def test_low_supply_voltage_drops_ecus_below_threshold():
    engine = ScenarioEngine(_scenario())
    _run(engine, 1.0)
    engine.inject({"type": "low_supply_voltage", "volts": 15.0}, 1.0)
    frames = _run(engine, 3.0, start=1.05)
    assert engine.dropped == {"engine", "transmission", "ebs", "air"}  # body controller works down to 12 V
    late = [f for f in frames[len(frames) // 2:] if f.arbitration_id is not None]
    assert {parse_id(f.arbitration_id).sa for f in late} == {0x21}
    assert decode_signal("battery_potential", _pgn_frames(frames, 0x21, 65271)[-1].data) == pytest.approx(15.0)


def test_communication_failure_and_stale_pgn():
    engine = ScenarioEngine(_scenario())
    _run(engine, 1.0)
    engine.inject({"type": "communication_failure", "ecu": "transmission"}, 1.0)
    engine.inject({"type": "stale_pgn", "ecu": "engine", "pgn": PGN_ET1}, 1.0)
    frames = _run(engine, 4.0, start=1.05)
    assert _from(frames, 0x03) == []
    assert _pgn_frames(frames, 0x00, PGN_ET1) == [] and _pgn_frames(frames, 0x00, PGN_EEC1)


def test_intermittent_condition_toggles():
    engine = ScenarioEngine(_scenario())
    engine.inject({"type": "intermittent", "on_s": 1.0, "off_s": 1.0,
                   "condition": {"type": "communication_failure", "ecu": "ebs"}}, 0.0)
    engine.step(0.5)
    assert "ebs" in engine.dropped
    engine.step(1.5)
    assert "ebs" not in engine.dropped
    engine.step(2.5)
    assert "ebs" in engine.dropped


def test_bus_errors_and_bus_off():
    engine = ScenarioEngine(_scenario())
    engine.inject({"type": "bus_errors", "error_frames_per_s": 10}, 0.0)
    frames = _run(engine, 2.0)
    assert 15 <= sum(1 for f in frames if f.arbitration_id is None) <= 21
    off = ScenarioEngine(_scenario())
    off.inject({"type": "bus_off"}, 0.0)
    assert [f for f in _run(off, 1.0) if f.arbitration_id is not None] == [] and off.bus_off


def test_deterministic_replay():
    first = _run(ScenarioEngine(_scenario("s02_boost_sensor_shorted_high")), 12.0)
    second = _run(ScenarioEngine(_scenario("s02_boost_sensor_shorted_high")), 12.0)
    assert first == second and len(first) > 500
    other_seed = _run(ScenarioEngine(_scenario("s02_boost_sensor_shorted_high"), seed=99), 12.0)
    assert other_seed != first  # random walks differ with another seed


def test_runner_speed_pause_and_limits():
    clock = [100.0]
    runner = ScenarioRunner(_scenario(), clock=lambda: clock[0])
    runner.frames_due()
    clock[0] += 2.0
    runner.frames_due()
    assert runner.sim_time == pytest.approx(2.0)
    runner.set_speed(5.0)
    clock[0] += 1.0
    runner.frames_due()
    assert runner.sim_time == pytest.approx(7.0)
    runner.pause()
    clock[0] += 10.0
    assert runner.frames_due() == []  # paused: time stands still, nothing new is due
    assert runner.sim_time == pytest.approx(7.0)
    runner.resume()
    clock[0] += 1.0
    runner.frames_due()
    assert runner.sim_time == pytest.approx(12.0)
    with pytest.raises(ValueError):
        runner.set_speed(3.0)
    runner.resync()
    clock[0] += 50.0
    runner.frames_due()
    assert runner.sim_time == pytest.approx(12.0)  # no jump over a period without connection
