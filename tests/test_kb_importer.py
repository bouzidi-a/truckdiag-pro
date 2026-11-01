import zipfile

from app.models import SpnDefinition
from app.services.kb_importer import KnowledgeImporter
from app.services.knowledge_base import KnowledgeBase


def test_csv_preview_commit_and_conflict_policy(db, tmp_path):
    KnowledgeBase(db).load_seed()
    path = tmp_path / "licensed.csv"
    path.write_text(
        "spn,name_en,name_fr,unit,system,verification_status\n"
        "7000,Licensed signal,Signal sous licence,kPa,engine,verified\n"
        "102,Imported manifold,Collecteur importé,kPa,engine,requires_oem_verification\n",
        encoding="utf-8",
    )
    importer = KnowledgeImporter(db)
    preview = importer.preview(path)
    assert preview.can_commit
    assert [item.spn for item in preview.conflicts] == [102]
    result = importer.commit(preview)
    assert (result.written, result.skipped, result.overwritten) == (1, 1, 0)
    with db.session() as session:
        row = session.get(SpnDefinition, 7000)
        assert row.source == "imported: licensed.csv"
        assert row.verification_status == "requires_oem_verification"

    confirmed = importer.commit(preview, confirm_overwrite=True)
    assert (confirmed.written, confirmed.skipped, confirmed.overwritten) == (0, 0, 2)
    assert KnowledgeBase(db).spn(102).name_en == "Imported manifold"


def test_dbc_requires_explicit_spn_attribute_and_imports_it(db, tmp_path):
    path = tmp_path / "tiny.dbc"
    path.write_text(
        'BO_ 1 Example: 8 Vector__XXX\n SG_ Boost_Pressure : 0|16@1+ (1,0) [0|1000] "kPa" Vector__XXX\n'
        'BA_ "SPN" SG_ 1 Boost_Pressure 7100;\n',
        encoding="utf-8",
    )
    preview = KnowledgeImporter(db).preview(path)
    assert not preview.errors
    assert preview.rows[0].definition.spn == 7100
    assert preview.rows[0].definition.name_en == "Boost Pressure"


def test_dbc_does_not_guess_spn_from_signal_name(db, tmp_path):
    path = tmp_path / "unsafe.dbc"
    path.write_text('SG_ SPN_102 : 0|16@1+ (1,0) [0|1] "kPa" Node\n', encoding="utf-8")
    preview = KnowledgeImporter(db).preview(path)
    assert preview.errors


def test_minimal_xlsx_first_sheet(db, tmp_path):
    path = tmp_path / "licensed.xlsx"
    worksheet = """<?xml version="1.0" encoding="UTF-8"?>
    <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
      <row r="1"><c r="A1" t="inlineStr"><is><t>spn</t></is></c><c r="B1" t="inlineStr"><is><t>name</t></is></c></row>
      <row r="2"><c r="A2"><v>7200</v></c><c r="B2" t="inlineStr"><is><t>Licensed XLSX signal</t></is></c></row>
    </sheetData></worksheet>"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/worksheets/sheet1.xml", worksheet)
    preview = KnowledgeImporter(db).preview(path)
    assert not preview.errors
    assert preview.rows[0].definition.spn == 7200


def test_preview_errors_block_commit(db, tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("spn,name\nnot-a-number,Example\n", encoding="utf-8")
    importer = KnowledgeImporter(db)
    preview = importer.preview(path)
    assert preview.errors
    try:
        importer.commit(preview)
    except ValueError as exc:
        assert "containing errors" in str(exc)
    else:
        raise AssertionError("invalid preview was committed")
