"""Stage 06: signal decoding, DBC loading, staleness, quality, recorder, export, playback."""

import csv
import json
import time

import pytest

from app.communication.frame import CanFrame
from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.signals import SignalCatalog, SignalDefinition, SignalStatus
from app.services.export import export_csv, export_json, load_recording
from app.services.live_decoder import LiveStore, SignalValue, decode_message
from app.services.playback import Playback, samples_from_recording
from app.services.recorder import Recorder
from app.services.staleness import is_stale, quality, timeout_for

CATALOG = SignalCatalog.from_seed()

# Hand-built payloads: (pgn, data, {signal: expected physical value}) — values worked out by hand from the
# table's resolution and offset (little-endian).
NORMAL = [
    (61444, "FF FF 87 40 1A FF FF FF", {"engine_torque": 10.0, "engine_speed": 840.0}),  # 0x1A40 × 0.125
    (65265, "FF 00 14 FF FF FF FF FF", {"vehicle_speed": 20.0}),  # 0x1400 / 256
    (65262, "7D FF FF FF FF FF FF FF", {"coolant_temp": 85.0}),  # 125 − 40
    (65263, "78 FF FF 55 FF FF FF FF", {"fuel_delivery_pressure": 480.0, "oil_pressure": 340.0}),
    (65266, "40 00 FF FF FF FF FF FF", {"fuel_rate": 3.2}),  # 64 × 0.05
    (65269, "FF FF FF 40 25 FF FF FF", {"ambient_temp": 25.0}),  # 0x2540 × 0.03125 − 273
    (65270, "FF 32 FF FF FF 20 3B FF", {"intake_manifold_pressure": 100.0, "exhaust_temp": 200.0}),
    (65271, "FF FF FF FF 2C 02 FF FF", {"battery_potential": 27.8}),  # 556 × 0.05
    (65215, "00 0A FF FF FF FF FF FF", {"wheel_speed": 10.0}),
    (65198, "FF FF 6A 69 FF FF FF FF", {"air_pressure": 848.0, "air_pressure_2": 840.0}),
]


def _message(pgn: int, data: str, sa: int = 0) -> J1939Message:
    priority = 3 if pgn == 61444 else 6
    arbitration_id = (priority << 26) | (pgn << 8) | sa
    return J1939Message.from_frame(CanFrame(arbitration_id, True, bytes.fromhex(data), timestamp=1.0))


@pytest.mark.parametrize(("pgn", "data", "expected"), NORMAL)
def test_every_starter_signal_decodes(pgn, data, expected):
    values = {v.key: v for v in decode_message(CATALOG, _message(pgn, data))}
    for key, value in expected.items():
        assert values[key].status is SignalStatus.OK, key
        assert values[key].value == pytest.approx(value), key
    assert {k for pgn_, _, e in NORMAL for k in e} == {d.key for d in CATALOG.all()}  # all 14 covered


def test_not_available_error_and_out_of_range():
    coolant = CATALOG.get("coolant_temp")
    assert coolant.decode(bytes.fromhex("FF" * 8)).status is SignalStatus.NOT_AVAILABLE
    assert coolant.decode(bytes.fromhex("FE" + "FF" * 7)).status is SignalStatus.ERROR
    assert coolant.decode(bytes.fromhex("FC" + "FF" * 7)).status is SignalStatus.ERROR  # reserved
    hot = coolant.decode(bytes.fromhex("B4" + "FF" * 7))  # 180 − 40 = 140 °C > 120
    assert hot.status is SignalStatus.OUT_OF_RANGE and hot.value == 140.0
    speed = CATALOG.get("engine_speed")
    assert speed.decode(bytes.fromhex("FFFFFF00FEFFFFFF")).status is SignalStatus.ERROR  # 0xFE00
    assert speed.decode(bytes.fromhex("FFFFFF00FFFFFFFF")).status is SignalStatus.NOT_AVAILABLE  # 0xFF00
    assert speed.decode(b"\x00\x00").status is SignalStatus.ERROR  # too short


def test_bar_display_and_bit_fields():
    oil = CATALOG.get("oil_pressure")
    assert oil.display(340.0) == (3.4, "bar")
    assert oil.display_text(340.0) == "3.40 bar"
    assert oil.range_text() == "0 – 10 bar"
    status = SignalDefinition(key="two_bit", pgn=65000, name_en="x", name_fr="x", start_bit=4, bit_length=2,
                              resolution=1, source="test")
    assert status.decode(bytes([0b00010000])).value == 1
    assert status.decode(bytes([0b00100000])).status is SignalStatus.ERROR
    assert status.decode(bytes([0b00110000])).status is SignalStatus.NOT_AVAILABLE
    assert all(d.source and d.verification == "requires_oem_verification" for d in CATALOG.all())


DBC = """VERSION ""

BO_ 2364540158 EEC1: 8 Vector__XXX
 SG_ EngSpeed : 24|16@1+ (0.125,0) [0|8031.875] "rpm" Vector__XXX
 SG_ Custom : 0|8@1+ (1,0) [0|250] "" Vector__XXX

BA_DEF_ SG_ "SPN" INT 0 524287;
BA_ "SPN" SG_ 2364540158 EngSpeed 190;
"""


def test_tiny_dbc_overrides_and_adds(tmp_path):
    path = tmp_path / "tiny.dbc"
    path.write_text(DBC, encoding="utf-8")
    catalog = SignalCatalog.from_seed()
    assert catalog.load_dbc(path) == 2
    assert "engine_speed" not in catalog  # same (PGN 61444, SPN 190): the DBC row replaces the seed row
    speed = catalog.get("dbc_engspeed")
    assert (speed.pgn, speed.spn, speed.source) == (61444, 190, "imported: tiny.dbc")
    assert catalog.get("dbc_custom").spn is None
    values = {v.key: v.value for v in decode_message(catalog, _message(61444, "05 FF 87 40 1A FF FF FF"))}
    assert values["dbc_engspeed"] == 840.0 and values["dbc_custom"] == 5.0


# --- staleness and quality ---

def test_timeout_rule():
    assert timeout_for(0.02, 3.0) == 3.0
    assert timeout_for(2.0, 3.0) == 6.0
    assert is_stale(10.0, 13.5, 3.0) and not is_stale(10.0, 12.9, 3.0)


def test_missing_ok_and_stale_with_fake_clock():
    now = [100.0]
    store = LiveStore(CATALOG, lambda: 3.0, clock=lambda: now[0])
    assert store.signal("coolant_temp").status is SignalStatus.MISSING
    store.feed(SignalValue("coolant_temp", 110, 0, 85.0, 125, 100.0, SignalStatus.OK))
    now[0] = 102.0
    current = store.signal("coolant_temp")
    assert current.status is SignalStatus.OK and current.age_s == pytest.approx(2.0)
    now[0] = 103.5  # > max(3 s, 3 × 1 s)
    stale = store.signal("coolant_temp")
    assert stale.status is SignalStatus.STALE and stale.value == 85.0 and not stale.is_current
    assert stale.age_s == pytest.approx(3.5)
    missing = [s for s in store.snapshot() if s.status is SignalStatus.MISSING]
    assert len(missing) == 13 and all(s.source_address is None for s in missing)


def test_quality_with_gaps():
    times = [i * 0.1 for i in range(50)] + [8.0 + i * 0.1 for i in range(20)]  # 5 s, a 3 s gap, 2 s
    bad = [False] * 60 + [True] * 10
    q = quality(times, bad, 0.1, now=10.0)
    assert q.max_gap_s == pytest.approx(3.1, abs=0.01)
    assert q.bad_percent == pytest.approx(100 * 10 / 70)
    assert q.rate_hz == pytest.approx(7.0, abs=0.2) and q.expected_hz == 10.0 and q.rate_ratio < 1
    assert quality([], [], 0.1, now=5.0).updates == 0


# --- recorder, export, playback ---

def _fake_samples(count: int, start: float):
    return [SignalValue("oil_pressure", 100, 0, 300.0 + (i % 10), 75, start + i / 2000, SignalStatus.OK)
            for i in range(count)]


def test_recorder_batches_2000_per_second_without_blocking(db, audit):
    store = LiveStore(CATALOG)
    clock = [50.0]
    recorder = Recorder(db, audit, store, clock=lambda: clock[0])
    recording_id = recorder.start()
    samples = _fake_samples(20_000, 50.0)  # 10 s at 2,000 values/s
    t0 = time.perf_counter()
    for sample in samples:
        store.feed(sample)
    feeding = time.perf_counter() - t0
    assert feeding < 2.0, feeding  # the listener thread is never held up by the database
    recorder.add_marker("idle")
    clock[0] = 60.0
    summary = recorder.stop()
    assert summary.samples == 20_000 and summary.duration_s == pytest.approx(10.0)
    data = load_recording(db, recording_id)
    assert len(data.samples) == 20_000 and data.markers == [(0.0, "idle")]
    assert {e.action for e in audit.recent(category="user_action")} >= {"live_recording_started",
                                                                       "live_recording_stopped"}


def _recorded(db, audit, samples):
    store = LiveStore(CATALOG)
    recorder = Recorder(db, audit, store, clock=lambda: 0.0)
    recording_id = recorder.start()
    for sample in samples:
        store.feed(sample)
    recorder.stop()
    return recording_id


def test_export_csv_and_json_round_trip(db, audit, tmp_path):
    samples = [
        SignalValue("oil_pressure", 100, 0, 340.0, 85, 1.0, SignalStatus.OK),
        SignalValue("coolant_temp", 110, 0, None, 255, 1.5, SignalStatus.NOT_AVAILABLE),
        SignalValue("engine_speed", 190, 0, 650.0, 5200, 2.0, SignalStatus.OK),
    ]
    recording_id = _recorded(db, audit, samples)
    path = tmp_path / "rec.csv"
    assert export_csv(db, recording_id, path, CATALOG, "en") == 3
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    assert [(r["signal"], r["value"], r["unit"], r["status"]) for r in rows] == [
        ("oil_pressure", "3.4", "bar", "ok"), ("coolant_temp", "", "°C", "not_available"),
        ("engine_speed", "650", "rpm", "ok")]
    fr = tmp_path / "rec_fr.csv"
    export_csv(db, recording_id, fr, CATALOG, "fr")
    fr_rows = list(csv.DictReader(fr.open(encoding="utf-8-sig"), delimiter=";"))
    assert fr_rows[0]["value"] == "3,4" and fr_rows[0]["name"] == "Pression d'huile moteur"
    out = tmp_path / "rec.json"
    export_json(db, recording_id, out, CATALOG)
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["samples"][0] == {"t_s": 1.0, "source_address": 0, "spn": 100, "signal": "oil_pressure",
                                      "name": "Engine oil pressure", "value": 3.4, "unit": "bar",
                                      "raw_unit_value": 340.0, "status": "ok"}


def test_playback_gives_the_same_values_as_live_at_1x(db, audit):
    live = [SignalValue("engine_speed", 190, 0, 600.0 + i, None, 10.0 + i * 0.5, SignalStatus.OK) for i in range(10)]
    recording_id = _recorded(db, audit, live)
    clock = [0.0]
    playback = Playback(samples_from_recording(db, recording_id), CATALOG, clock=lambda: clock[0])
    playback.tick()
    assert playback.store.signal("engine_speed").value == 600.0  # first sample at t = 0
    clock[0] = 2.0
    playback.tick()
    assert playback.store.signal("engine_speed").value == 604.0  # 1×: 2 s later = 5th sample
    playback.set_speed(4.0)
    clock[0] = 3.0
    playback.tick()
    assert playback.finished and playback.store.signal("engine_speed").value == 609.0
    played = [v for _t, v in playback.store.history("engine_speed", 0)]
    assert played == [s.value for s in live]
    with pytest.raises(ValueError):
        playback.set_speed(3.0)
