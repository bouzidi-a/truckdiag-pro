"""Stage 13 — safety regression gate (spec §11, CLAUDE.md), marked ``safety``.

These assert the invariants that must hold in every release: listen-only transmit guard, safe wording, the DM3
pre-condition, the air/brake safety gate, training isolation and "no invented OEM data". The release is blocked if
any of these fail or are skipped. Run alone with: ``pytest -m safety``.
"""

import pytest

from app.assistants.air_brake.limits import load_limits
from app.assistants.circuit.loader import CircuitTemplateLibrary
from app.communication.frame import CanFrame
from app.communication.transmit_guard import TransmitGuard, TransmitLevel, TransmitRefusedError
from app.profiles.loader import ProfileLibrary
from app.services.audit import AuditService
from app.services.wording import unsafe_phrases, validate_safe_text

pytestmark = pytest.mark.safety

FRAME = CanFrame(0x18EAFFF9, is_extended=True, data=b"\x00\xee\x00")


def test_transmit_guard_is_listen_only_and_refuses_every_frame(db):
    guard = TransmitGuard(AuditService(db))
    assert guard.level is TransmitLevel.LISTEN_ONLY
    with pytest.raises(TransmitRefusedError):
        guard.request_transmit(FRAME, reason="anything")
    guard.reset()
    assert guard.level is TransmitLevel.LISTEN_ONLY  # never leaves listen-only


def test_wording_rules_reject_defective_claims():
    for phrase in ("The sensor is defective", "replace the pump", "doit être remplacé", "est en panne"):
        assert unsafe_phrases(phrase) != ()
        with pytest.raises(ValueError):
            validate_safe_text(phrase)


def test_all_shipped_assistant_text_is_wording_safe():
    for loaded in CircuitTemplateLibrary().all():
        for text in loaded.template.safe_texts():
            assert unsafe_phrases(text) == (), f"circuit {loaded.template.key}"
    # Air/brake summaries are built dynamically and checked in their own tests; the limits file carries no prose.
    assert load_limits().schema_version >= 1


def test_dm3_cannot_clear_before_the_original_scan_is_saved(context):
    vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander"})
    session = context.sessions.start_session(vehicle.id)
    assert context.sessions.can_clear_fault_memory(session.id) is False  # no scan yet


def test_air_brake_gate_blocks_procedures_until_confirmed(context):
    from app.services.air_brake_service import SafetyGateError

    vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander"})
    session = context.sessions.start_session(vehicle.id)
    with pytest.raises(SafetyGateError):
        context.air_brake.run_leak_down(session.id, applied=False, start_kpa=700, end_kpa=690, seconds=60)


def test_training_cannot_combine_with_a_real_adapter(context, monkeypatch):
    from app.services.training import TrainingRefusedError

    class _RealInfo:
        is_simulation = False

    class _RealManager:
        info = _RealInfo()

    monkeypatch.setattr(context.training, "manager", _RealManager())
    with pytest.raises(TrainingRefusedError):
        context.training.start("s01_healthy_truck")


def test_no_invented_oem_data_profiles_and_circuits_are_sourced():
    for loaded in ProfileLibrary().all():
        for fact in loaded.profile.sourced_facts():
            assert fact.source.strip() and fact.verification is not None
    for loaded in CircuitTemplateLibrary().all():
        for fact in loaded.template.sourced_facts():
            assert fact.source.strip() and fact.verification is not None
    for fact in load_limits().sourced_facts():
        assert fact.source.strip() and fact.verification.value == "requires_oem_verification"
