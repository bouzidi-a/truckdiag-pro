"""Stage 12: report model → PDF, French text, training watermark, wording, search and versioning."""

from datetime import datetime, timedelta

import pytest
from pypdf import PdfReader

from app.reports.model import Workshop
from app.reports.pdf_builder import report_texts
from app.services.wording import unsafe_phrases

WORKSHOP = Workshop(name="Garage Bouzidi", address="Zone industrielle, Oran", phone="0555 00 00 00")


def _session(context, *, training=False, complaint="Perte de puissance et voyant moteur"):
    vehicle = context.sessions.save_vehicle(
        {"make": "Renault", "model": "Premium Lander", "vin": "VF622GPA000012345", "engine": "DXi 11"})
    tech = context.sessions.add_technician("Abdou")
    session = context.sessions.start_session(vehicle.id, technician_id=tech, is_training=training,
                                             complaint=complaint)
    context.sessions.add_measurement(session.id, "Air build-up time", 240.0, unit="s", expected_max=180.0,
                                     method="build_up")
    context.sessions.add_repair(session.id, "Replaced the air dryer cartridge", parts=[{"description": "cartridge"}])
    return session.id


def _text(path: str) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


def test_report_pdf_has_key_fields_and_french_accents(context):
    session_id = _session(context)
    report = context.reports.generate(session_id, "fr", workshop=WORKSHOP)
    assert report.version == 1 and report.vin == "VF622GPA000012345"
    text = _text(report.file_path)
    assert "Rapport de diagnostic" in text
    assert "Garage Bouzidi" in text
    assert "Réclamation" in text and "Perte de puissance" in text  # French accents preserved
    assert "VF622GPA000012345" in text
    assert "Air build-up time" in text  # measurement
    assert "ne prouvent pas" in text  # disclaimer in French


def test_english_report_renders(context):
    session_id = _session(context)
    report = context.reports.generate(session_id, "en", workshop=WORKSHOP)
    text = _text(report.file_path)
    assert "Diagnostic report" in text and "Complaint" in text
    assert "do not by themselves prove" in text  # English disclaimer


def test_training_report_is_watermarked(context):
    session_id = _session(context, training=True)
    report = context.reports.generate(session_id, "en", workshop=WORKSHOP)
    assert "NOT A VEHICLE REPORT" in _text(report.file_path)


def test_report_app_text_is_wording_safe(context):
    session_id = _session(context)
    for language in ("en", "fr"):
        texts = context.reports.validate_report_wording(session_id, language)
        for text in texts:
            assert unsafe_phrases(text) == (), text


def test_build_pdf_rejects_unsafe_app_text(context, monkeypatch):
    from app.reports import pdf_builder

    session_id = _session(context)
    monkeypatch.setattr(pdf_builder, "report_texts", lambda model: ["The injector is defective"])
    with pytest.raises(ValueError, match="Unsafe diagnostic wording"):
        context.reports.generate(session_id, "en", workshop=WORKSHOP)


def test_regenerate_creates_new_version_without_touching_the_first(context):
    session_id = _session(context)
    first = context.reports.generate(session_id, "fr", workshop=WORKSHOP)
    first_bytes = open(first.file_path, "rb").read()
    second = context.reports.generate(session_id, "en", workshop=WORKSHOP)
    assert second.version == 2 and second.file_path != first.file_path
    assert open(first.file_path, "rb").read() == first_bytes  # v1 untouched
    assert {r.version for r in context.reports.reports(session_id)} == {1, 2}


def test_finalize_marks_the_report(context):
    session_id = _session(context)
    report = context.reports.generate(session_id, "fr", workshop=WORKSHOP)
    assert not report.finalized
    finalized = context.reports.finalize(report.id)
    assert finalized.finalized
    assert context.reports.get(report.id).finalized


def test_search_by_vin_technician_date_and_complaint(context):
    session_id = _session(context)
    report = context.reports.generate(session_id, "fr", workshop=WORKSHOP)

    assert [r.report_id for r in context.report_search.search(vin="VF622")] == [report.report_id]
    assert context.report_search.search(vin="NOPE") == []
    assert [r.report_id for r in context.report_search.search(technician="Abdou")] == [report.report_id]
    assert [r.report_id for r in context.report_search.search(text_query="puissance")] == [report.report_id]
    assert context.report_search.search(text_query="helicopter") == []

    now = datetime.now()
    assert context.report_search.search(date_from=now + timedelta(days=1)) == []
    assert [r.report_id for r in context.report_search.search(date_from=now - timedelta(days=1))] \
        == [report.report_id]


def test_report_texts_exclude_technician_entries(context):
    """The wording guard covers app-generated text, not the technician's own notes/repairs."""
    session_id = _session(context)
    model = context.reports._collector.collect(session_id, "en", report_id="x", version=0, workshop=WORKSHOP)
    # The repair wording ("Replaced the...") is the technician's and is not in the guarded set.
    assert all("Replaced the air dryer" not in t for t in report_texts(model))
