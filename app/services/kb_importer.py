"""Local licensed-data importer for CSV, XLSX and small conventional DBC files.

Import is always two-step: preview validates and reports conflicts; commit writes
the already-previewed rows. Imported content never becomes repository seed data.
"""

from __future__ import annotations

import csv
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

from pydantic import ValidationError

from app.models import SpnDefinition
from app.services.db import Database
from app.services.knowledge_base import SpnSeedRow


@dataclass(frozen=True)
class ImportRow:
    definition: SpnSeedRow
    line: int


@dataclass(frozen=True)
class ImportConflict:
    spn: int
    existing_status: str
    reason: str


@dataclass(frozen=True)
class ImportPreview:
    path: Path
    rows: tuple[ImportRow, ...]
    conflicts: tuple[ImportConflict, ...]
    errors: tuple[str, ...]

    @property
    def can_commit(self) -> bool:
        return not self.errors


@dataclass(frozen=True)
class ImportResult:
    written: int
    skipped: int
    overwritten: int


class KnowledgeImporter:
    def __init__(self, db: Database) -> None:
        self._db = db

    def preview(self, path: Path) -> ImportPreview:
        path = Path(path)
        try:
            raw_rows = _read_rows(path)
        except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
            return ImportPreview(path, (), (), (str(exc),))
        rows: list[ImportRow] = []
        errors: list[str] = []
        seen: set[int] = set()
        for line, raw in raw_rows:
            try:
                normalized = _normalize(raw, path)
                item = SpnSeedRow.model_validate(normalized)
            except (ValidationError, ValueError) as exc:
                errors.append(f"row {line}: {exc}")
                continue
            if item.spn in seen:
                errors.append(f"row {line}: duplicate SPN {item.spn} in import")
                continue
            seen.add(item.spn)
            rows.append(ImportRow(item, line))
        conflicts: list[ImportConflict] = []
        with self._db.session() as session:
            for row in rows:
                existing = session.get(SpnDefinition, row.definition.spn)
                if existing is not None:
                    protected = existing.user_entered or existing.verification_status == "verified"
                    reason = "protected verified/user row" if protected else "existing definition"
                    conflicts.append(ImportConflict(existing.spn, existing.verification_status, reason))
        return ImportPreview(path, tuple(rows), tuple(conflicts), tuple(errors))

    def commit(self, preview: ImportPreview, *, confirm_overwrite: bool = False) -> ImportResult:
        if preview.errors:
            raise ValueError("Cannot commit an import preview containing errors")
        conflict_by_spn = {item.spn: item for item in preview.conflicts}
        written = skipped = overwritten = 0
        with self._db.session() as session:
            for import_row in preview.rows:
                item = import_row.definition
                existing = session.get(SpnDefinition, item.spn)
                conflict = conflict_by_spn.get(item.spn)
                if conflict is not None and not confirm_overwrite:
                    skipped += 1
                    continue
                values = item.model_dump() | {"user_entered": False, "seed_version": None}
                if existing is None:
                    session.add(SpnDefinition(**values))
                    written += 1
                else:
                    for key, value in values.items():
                        setattr(existing, key, value)
                    overwritten += 1
        return ImportResult(written, skipped, overwritten)


def _normalize(raw: dict[str, str], path: Path) -> dict[str, object]:
    lowered = {str(key).strip().casefold(): (value or "").strip() for key, value in raw.items()}
    spn_text = lowered.get("spn", "")
    if not spn_text.isdigit():
        raise ValueError("SPN must be a non-negative integer")
    name_en = lowered.get("name_en") or lowered.get("name") or lowered.get("signal")
    if not name_en:
        raise ValueError("name_en/name/signal is required")
    status = lowered.get("verification_status") or "requires_oem_verification"
    if status == "verified":
        # Import provenance alone is not enough to mark data verified in TruckDiag Pro.
        status = "requires_oem_verification"
    return {
        "spn": int(spn_text),
        "name_en": name_en,
        "name_fr": lowered.get("name_fr") or name_en,
        "unit": lowered.get("unit") or None,
        "system": lowered.get("system") or "unknown",
        "source": f"imported: {path.name}",
        "source_reference": lowered.get("source_reference") or None,
        "verification_status": status,
        "licence_note": lowered.get("licence_note") or "User-supplied licensed data; retained in local database.",
    }


def _read_rows(path: Path) -> list[tuple[int, dict[str, str]]]:
    suffix = path.suffix.casefold()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [(line, dict(row)) for line, row in enumerate(csv.DictReader(handle), start=2)]
    if suffix == ".xlsx":
        return _read_xlsx(path)
    if suffix == ".dbc":
        return _read_dbc(path)
    raise ValueError(f"Unsupported import format: {path.suffix}")


def _read_xlsx(path: Path) -> list[tuple[int, dict[str, str]]]:
    """Read the first XLSX worksheet without macros, formulas or external links."""
    ns = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        if "xl/workbook.xml" not in names:
            raise ValueError("XLSX must contain a first worksheet")
        worksheet_name = "xl/worksheets/sheet1.xml"
        rels_name = "xl/_rels/workbook.xml.rels"
        if rels_name in names:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            relation_id = None
            for sheet in workbook.iter():
                if sheet.tag.endswith("}sheet"):
                    relation_id = next(
                        (value for key, value in sheet.attrib.items() if key.endswith("}id")),
                        None,
                    )
                    break
            relationships = ET.fromstring(archive.read(rels_name))
            for relation in relationships:
                if relation.attrib.get("Id") == relation_id:
                    target = relation.attrib.get("Target", "")
                    worksheet_name = "xl/" + target.lstrip("/")
                    break
        if worksheet_name not in names:
            raise ValueError("XLSX first worksheet could not be resolved")
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.itertext()) for node in root.findall("x:si", ns)]
        sheet = ET.fromstring(archive.read(worksheet_name))
        matrix: list[tuple[int, list[str]]] = []
        for row in sheet.findall(".//x:sheetData/x:row", ns):
            values: dict[int, str] = {}
            for cell in row.findall("x:c", ns):
                ref = cell.attrib.get("r", "A1")
                letters = "".join(ch for ch in ref if ch.isalpha())
                column = _column_number(letters)
                kind = cell.attrib.get("t")
                value_node = cell.find("x:v", ns)
                inline = cell.find("x:is", ns)
                value = "" if value_node is None else (value_node.text or "")
                if kind == "s" and value:
                    value = shared[int(value)]
                elif kind == "inlineStr" and inline is not None:
                    value = "".join(inline.itertext())
                values[column] = value
            width = max(values, default=-1) + 1
            matrix.append((int(row.attrib.get("r", len(matrix) + 1)), [values.get(i, "") for i in range(width)]))
    if not matrix:
        return []
    headers = [value.strip() for value in matrix[0][1]]
    return [(line, dict(zip(headers, values, strict=False))) for line, values in matrix[1:]]


def _column_number(letters: str) -> int:
    value = 0
    for letter in letters.upper():
        value = value * 26 + ord(letter) - ord("A") + 1
    return value - 1


_SIGNAL = re.compile(r'^\s*SG_\s+(?P<name>[A-Za-z_][\w]*)\s*:\s*[^\[]*\[[^|]*\|[^\]]*\]\s*"(?P<unit>[^"]*)"')
_SPN_ATTRIBUTE = re.compile(r'^\s*BA_\s+"SPN"\s+SG_\s+\d+\s+(?P<name>\w+)\s+(?P<spn>\d+)\s*;')


def _read_dbc(path: Path) -> list[tuple[int, dict[str, str]]]:
    signals: dict[str, tuple[int, str]] = {}
    spns: dict[str, int] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if match := _SIGNAL.match(line):
            signals[match.group("name")] = (line_number, match.group("unit"))
        elif match := _SPN_ATTRIBUTE.match(line):
            spns[match.group("name")] = int(match.group("spn"))
    rows = []
    for name, spn in spns.items():
        if name in signals:
            line, unit = signals[name]
            rows.append((line, {"spn": str(spn), "name": name.replace("_", " "), "unit": unit}))
    if signals and not rows:
        raise ValueError('DBC signals need an explicit BA_ "SPN" SG_ attribute; names are not guessed')
    return rows
