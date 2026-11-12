"""Build a session PDF report with ReportLab/Platypus (stage 12).

Layout only — the content is already resolved in the :class:`ReportModel` (in the report's language). The page
separates ECU-reported facts, app suggestions and technician entries, carries the fixed disclaimer on every page,
numbers the pages and the report, and stamps a clear watermark on training reports.
"""

from __future__ import annotations

import os
from pathlib import Path

from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.i18n import tr_lang
from app.reports.model import ReportModel
from app.reports.styles import (
    ACTIVE,
    HEAD_BG,
    MARGIN,
    PAGE_SIZE,
    PREVIOUS,
    RULE,
    SEVERITY_COLORS,
    build_styles,
)
from app.services.wording import validate_safe_text
from reportlab.lib import colors


def _esc(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class _Builder:
    def __init__(self, model: ReportModel) -> None:
        self.model = model
        self.lang = model.language
        self.styles = build_styles()
        self.width = PAGE_SIZE[0] - 2 * MARGIN

    def L(self, key: str, **kw) -> str:
        return tr_lang(self.lang, key, **kw)

    def P(self, text: str, style: str = "Body") -> Paragraph:
        return Paragraph(_esc(text), self.styles[style])

    def cell(self, text: str, style: str = "Cell") -> Paragraph:
        return Paragraph(_esc(text), self.styles[style])

    # --- tables ---

    def _kv_table(self, pairs: list[tuple[str, str]]) -> Table:
        rows = [[self.cell(k, "CellBold"), self.cell(v or "—")] for k, v in pairs]
        table = Table(rows, colWidths=[self.width * 0.30, self.width * 0.70])
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, RULE),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return table

    def _grid(self, headers: list[str], data: list[list[str]], widths: list[float],
              severity_column: int | None = None, group_colors: dict[int, object] | None = None) -> Table:
        head = [self.cell(h, "CellHead") for h in headers]
        body = [[self.cell(c) for c in row] for row in data]
        table = Table([head, *body], colWidths=[self.width * w for w in widths], repeatRows=1)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.25, RULE),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ]
        for index, row in enumerate(data, start=1):
            if severity_column is not None:
                color = SEVERITY_COLORS.get(row[severity_column])
                if color is not None:
                    style.append(("TEXTCOLOR", (severity_column, index), (severity_column, index), color))
            if group_colors and index - 1 in group_colors:
                pass
        table.setStyle(TableStyle(style))
        return table

    def _section(self, story: list, key: str) -> None:
        story.append(Paragraph(_esc(self.L(key)), self.styles["Section"]))

    # --- story ---

    def story(self) -> list:
        m = self.model
        story: list = []
        # Header: workshop + report id/title.
        header_cells = [[self._workshop_cell(), self._id_cell()]]
        header = Table(header_cells, colWidths=[self.width * 0.6, self.width * 0.4])
        header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(header)
        story.append(Spacer(1, 4))
        story.append(Paragraph(_esc(self.L("report.title")), self.styles["Title"]))
        story.append(Spacer(1, 6))

        self._section(story, "report.section.vehicle")
        story.append(self._kv_table([
            (self.L("report.vin"), m.vehicle.vin),
            (self.L("report.make"), f"{m.vehicle.make} {m.vehicle.model}".strip()),
            (self.L("report.year"), m.vehicle.model_year),
            (self.L("report.engine"), m.vehicle.engine),
            (self.L("report.gearbox"), m.vehicle.gearbox),
            (self.L("report.registration"), m.vehicle.registration),
            (self.L("report.technician"), m.technician_name),
            (self.L("report.date"), m.date_time),
            (self.L("report.complaint"), m.complaint),
            (self.L("report.warning_lamps"), m.warning_lamps),
            (self.L("report.conditions"), m.driving_conditions),
            (self.L("report.odometer"), m.odometer),
            (self.L("report.hours"), m.engine_hours),
        ]))

        c = m.connection
        if any([c.interface_type, c.connector_type, c.bitrate, c.status, c.battery_voltage]):
            self._section(story, "report.section.connection")
            story.append(self._kv_table([
                (self.L("report.interface"), c.interface_type),
                (self.L("report.connector"), c.connector_type),
                (self.L("report.cable"), c.adapter_cable),
                (self.L("report.channel"), c.can_channel),
                (self.L("report.bitrate"), c.bitrate),
                (self.L("report.status"), c.status),
                (self.L("report.connector_tests"), c.connector_tests),
                (self.L("report.battery"), c.battery_voltage),
            ]))

        self._faults_section(story)
        self._comparison_section(story)
        self._live_section(story)
        self._measurements_section(story)
        self._graphs_section(story)
        self._list_section(story, "report.section.notes", m.notes)
        self._list_section(story, "report.section.next_steps", m.next_steps,
                           note="report.app_suggestion_note")
        self._repairs_section(story)
        self._signatures_section(story)
        story.append(Spacer(1, 8))
        story.append(Paragraph(_esc(self.L("report.disclaimer")), self.styles["Disclaimer"]))
        return story

    def _workshop_cell(self) -> Paragraph:
        w = self.model.workshop
        lines = [f"<b>{_esc(w.name or self.L('report.workshop_default'))}</b>"]
        if w.address:
            lines.append(_esc(w.address))
        if w.phone:
            lines.append(_esc(w.phone))
        return Paragraph("<br/>".join(lines), self.styles["Body"])

    def _id_cell(self) -> Paragraph:
        m = self.model
        lines = [
            f"<b>{_esc(self.L('report.report_id'))}:</b> {_esc(m.report_id)}",
            f"<b>{_esc(self.L('report.version'))}:</b> {m.version}",
            _esc(m.created_at.strftime("%Y-%m-%d %H:%M")),
        ]
        return Paragraph("<br/>".join(lines), self.styles["Small"])

    def _faults_section(self, story: list) -> None:
        active = self.model.active_faults
        previous = self.model.previously_active_faults
        if not active and not previous:
            return
        headers = [self.L("report.col.spn"), self.L("report.col.fmi"), self.L("report.col.oc"),
                   self.L("report.col.ecu"), self.L("report.col.description"), self.L("report.col.severity")]
        widths = [0.08, 0.07, 0.06, 0.20, 0.44, 0.15]
        if active:
            self._section(story, "report.section.faults")
            rows = [[str(f.spn), str(f.fmi), f.oc, f.ecu, f.description,
                     self.L(f"faults.severity.{f.severity}")] for f in active]
            story.append(self._grid(headers, rows, widths, severity_column=5))
        if previous:
            self._section(story, "report.section.previously_active")
            rows = [[str(f.spn), str(f.fmi), f.oc, f.ecu, f.description,
                     self.L(f"faults.severity.{f.severity}")] for f in previous]
            story.append(self._grid(headers, rows, widths, severity_column=5))

    def _comparison_section(self, story: list) -> None:
        if not self.model.comparison:
            return
        self._section(story, "report.section.comparison")
        headers = [self.L("report.col.dm"), self.L("report.cleared"), self.L("report.new"),
                   self.L("report.still_present")]
        rows = [[c.dm_type, c.cleared, c.new, c.still_present] for c in self.model.comparison]
        story.append(self._grid(headers, rows, [0.12, 0.30, 0.28, 0.30]))

    def _live_section(self, story: list) -> None:
        if not self.model.live_values:
            return
        self._section(story, "report.section.live")
        headers = [self.L("report.col.parameter"), self.L("report.col.value"), self.L("report.col.status")]
        rows = [[v.name, f"{v.value} {v.unit}".strip(), v.status] for v in self.model.live_values]
        story.append(self._grid(headers, rows, [0.5, 0.25, 0.25]))

    def _measurements_section(self, story: list) -> None:
        if not self.model.measurements:
            return
        self._section(story, "report.section.measurements")
        headers = [self.L("report.col.measurement"), self.L("report.col.reading"), self.L("report.col.expected"),
                   self.L("report.col.result"), self.L("report.col.method")]
        rows = [[x.name, x.value, x.expected, self.L(f"test.outcome.{x.outcome}") if x.outcome else "—", x.method]
                for x in self.model.measurements]
        story.append(self._grid(headers, rows, [0.34, 0.18, 0.18, 0.15, 0.15]))

    def _graphs_section(self, story: list) -> None:
        images = [p for p in self.model.graph_images if os.path.exists(p)]
        if not images:
            return
        self._section(story, "report.section.graphs")
        for path in images:
            story.append(Image(path, width=self.width, height=self.width * 0.4))
            story.append(Spacer(1, 4))

    def _list_section(self, story: list, title_key: str, items, note: str | None = None) -> None:
        if not items:
            return
        self._section(story, title_key)
        if note:
            story.append(Paragraph(_esc(self.L(note)), self.styles["Small"]))
        for item in items:
            story.append(Paragraph("• " + _esc(item), self.styles["Body"]))

    def _repairs_section(self, story: list) -> None:
        if not self.model.repairs:
            return
        self._section(story, "report.section.repairs")
        headers = [self.L("report.col.work"), self.L("report.col.parts"), self.L("report.col.time")]
        rows = [[r.work, r.parts, r.minutes] for r in self.model.repairs]
        story.append(self._grid(headers, rows, [0.55, 0.30, 0.15]))

    def _signatures_section(self, story: list) -> None:
        self._section(story, "report.section.signatures")
        line = "_______________________________"
        data = [[self.cell(self.L("report.sign_technician"), "CellBold"),
                 self.cell(self.L("report.sign_customer"), "CellBold")],
                [self.cell(line), self.cell(line)]]
        table = Table(data, colWidths=[self.width * 0.5, self.width * 0.5])
        table.setStyle(TableStyle([("TOPPADDING", (0, 1), (-1, 1), 18)]))
        story.append(table)

    # --- page furniture ---

    def _on_page(self, canvas, doc) -> None:
        canvas.saveState()
        if self.model.is_training:
            canvas.saveState()
            canvas.translate(PAGE_SIZE[0] / 2, PAGE_SIZE[1] / 2)
            canvas.rotate(45)
            canvas.setFont(f"{self.styles['Watermark'].fontName}", 34)
            canvas.setFillColor(colors.Color(0.85, 0.2, 0.2, 0.18))
            canvas.drawCentredString(0, 0, self.L("report.training_watermark"))
            canvas.restoreState()
        canvas.setFont(self.styles["Small"].fontName, 7.5)
        canvas.setFillColor(PREVIOUS if self.model.is_training else RULE)
        footer = self.L("report.page", id=self.model.report_id, n=doc.page)
        canvas.setFillColorRGB(0.42, 0.45, 0.5)
        canvas.drawString(MARGIN, 10 * mm, _esc(footer))
        canvas.drawRightString(PAGE_SIZE[0] - MARGIN, 10 * mm, _esc(self.L("report.disclaimer_short")))
        canvas.restoreState()


def report_texts(model: ReportModel) -> list[str]:
    """The **app-generated** text in the report — fault descriptions, app suggestions and measurement labels.

    This is what the wording rules guard: the app never asserts a part is defective. The technician's own notes and
    repair entries are their conclusions (a separate section) and are not rewritten.
    """
    texts = [f.description for f in model.faults]
    texts += list(model.next_steps)
    texts += [m.name for m in model.measurements]
    return [t for t in texts if t]


def build_pdf(model: ReportModel, out_path: Path) -> Path:
    # Guard: the app-generated prose must never claim a part is defective (CLAUDE.md wording rules).
    validate_safe_text(report_texts(model))
    builder = _Builder(model)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path), pagesize=PAGE_SIZE, leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=18 * mm, title=model.report_id)
    doc.build(builder.story(), onFirstPage=builder._on_page, onLaterPages=builder._on_page)
    return out_path
