"""Circuit assistant tab (stage 10): walk a guided electrical test and record it to the session's test plan.

Pick an open session and a circuit template (or arrive from a fault's "test this circuit"), read the steps with
their safety notes, ignition state and meter setup, type each measurement into a big numeric field, and press
**Record to test plan**. The app interprets the readings against the expected ranges and writes one cautious
summary plus one measurement per reading into the session. Every numeric expectation shows its verification
badge; nothing is transmitted (listen-only) and nothing is written to any ECU.
"""

from __future__ import annotations

import html
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.assistants.circuit.schema import CircuitTemplate, Sourced, Verification
from app.i18n import current_language, tr
from app.services.circuit_service import CircuitService, CircuitServiceError
from app.services.connection import ConnectionManager
from app.services.live_decoder import LiveDataHub
from app.services.session_service import SessionError, SessionService

BADGE_COLORS = {
    Verification.VERIFIED: "#067647",
    Verification.WORKSHOP_EXPERIENCE: "#1f6fc4",
    Verification.REQUIRES_OEM_VERIFICATION: "#b54708",
}
RESULT_COLORS = {"pass": "#067647", "fail": "#b42318", "inconclusive": "#b54708"}
LIST_SEPARATOR = "  ·  "
NOT_MEASURED = -1.0e6  # the spin box's minimum means "reading not taken" (→ inconclusive)
LIVE_REFRESH_MS = 1000


def badge_text(verification: Verification) -> str:
    color = BADGE_COLORS[verification]
    return (f"<span style='color:{color};font-weight:bold'>"
            f"[{html.escape(tr(f'profile.verify.{verification.value}'))}]</span>")


class CircuitAssistantTab(QWidget):
    def __init__(
        self,
        service: CircuitService,
        sessions: SessionService,
        manager: ConnectionManager,
        hub: LiveDataHub,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.sessions = sessions
        self.manager = manager
        self.hub = hub
        self.session_id: int | None = None
        self._spins: dict[str, QDoubleSpinBox] = {}
        self._live_spns: list[int] = []
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.intro.setObjectName("secondary")

        self.session_combo = QComboBox()
        self.session_combo.setMinimumWidth(300)
        self.session_combo.currentIndexChanged.connect(self._session_picked)
        self.component_combo = QComboBox()
        self.component_combo.setMinimumWidth(320)
        self.component_combo.currentIndexChanged.connect(lambda *_: self._build_steps())
        self.reload_button = QPushButton()
        self.reload_button.clicked.connect(self.reload)
        self.session_label = QLabel()
        self.component_label = QLabel()
        top = QHBoxLayout()
        top.addWidget(self.session_label)
        top.addWidget(self.session_combo, 1)
        top.addWidget(self.component_label)
        top.addWidget(self.component_combo, 1)
        top.addWidget(self.reload_button)

        self.live_label = QLabel()
        self.live_label.setObjectName("secondary")
        self.live_label.setWordWrap(True)

        # Scrollable step form.
        self.steps_host = QWidget()
        self.steps_layout = QVBoxLayout(self.steps_host)
        self.steps_layout.setContentsMargins(0, 0, 0, 0)
        self.steps_layout.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.steps_host)

        self.record_button = QPushButton()
        self.record_button.setProperty("primary", True)
        self.record_button.clicked.connect(self.record)
        self.summary = QTextBrowser()
        self.summary.setMaximumHeight(170)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.record_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.intro)
        layout.addLayout(top)
        layout.addWidget(self.live_label)
        layout.addWidget(scroll, 1)
        layout.addLayout(actions)
        layout.addWidget(self.summary)

        self._fill_components()
        self.refresh_sessions()

        self._timer = QTimer(self)
        self._timer.setInterval(LIVE_REFRESH_MS)
        self._timer.timeout.connect(self._update_live)
        self._timer.start()
        self.retranslate_ui()

    # --- data ---

    def _fill_components(self) -> None:
        self.component_combo.blockSignals(True)
        current = self.component_combo.currentData()
        self.component_combo.clear()
        for loaded in self.service.templates():
            name = loaded.template.component_fr if current_language() == "fr" else loaded.template.component_en
            self.component_combo.addItem(name, loaded.template.key)
        index = self.component_combo.findData(current)
        self.component_combo.setCurrentIndex(max(0, index))
        self.component_combo.blockSignals(False)

    def refresh_sessions(self) -> None:
        self.session_combo.blockSignals(True)
        current = self.session_combo.currentData()
        self.session_combo.clear()
        self.session_combo.addItem("—", None)
        for data in self.sessions.sessions():
            label = tr("session.item", id=data.id, when=f"{data.started_at:%Y-%m-%d %H:%M}",
                       who=data.customer_name or "—")
            if data.is_training:
                label += " · " + tr("session.training")
            self.session_combo.addItem(label, data.id)
        index = self.session_combo.findData(current if current is not None else self.session_id)
        self.session_combo.setCurrentIndex(max(0, index))
        self.session_combo.blockSignals(False)
        self.session_id = self.session_combo.currentData()
        self._update_record_enabled()

    def _session_picked(self) -> None:
        self.session_id = self.session_combo.currentData()
        self._update_record_enabled()

    def set_session(self, session_id: int | None) -> None:
        index = self.session_combo.findData(session_id)
        if index >= 0:
            self.session_combo.setCurrentIndex(index)

    @property
    def current_template(self) -> CircuitTemplate | None:
        key = self.component_combo.currentData()
        return self.service.template(key) if key else None

    # --- building the step form ---

    def _build_steps(self) -> None:
        while self.steps_layout.count():
            item = self.steps_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._spins = {}
        self.summary.clear()
        template = self.current_template
        if template is None:
            return

        if template.safety_notes:
            notes = "<br>".join("• " + html.escape(self._safety_text(note)) for note in template.safety_notes)
            self.steps_layout.addWidget(self._card(tr("circuit.safety_heading"), notes))
        if template.wires:
            wires = "<br>".join(
                f"• <b>{html.escape(w.label_fr if current_language() == 'fr' else w.label_en)}</b> "
                f"({html.escape(tr(f'circuit.role.{w.role.value}'))})" for w in template.wires)
            pin = template.connector_pinout
            wires += (f"<br><i>{html.escape(tr('circuit.pinout'))}:</i> "
                      f"{html.escape(pin.value)} {self._badge(pin)}")
            self.steps_layout.addWidget(self._card(tr("circuit.wires_heading"), wires))

        lang = current_language()
        for index, step in enumerate(template.steps, start=1):
            card = QFrame()
            card.setObjectName("glassCard")
            box = QVBoxLayout(card)
            title = QLabel(f"<b>{html.escape(tr('circuit.step', n=index))}</b> — "
                           f"{html.escape(step.instruction_fr if lang == 'fr' else step.instruction_en)}")
            title.setWordWrap(True)
            box.addWidget(title)
            meta = []
            meta.append(tr("circuit.ignition_label", state=tr(f"circuit.ignition.{step.ignition.value}")))
            setup = step.meter_setup_fr if lang == "fr" else step.meter_setup_en
            if setup:
                meta.append(tr("circuit.meter", setup=setup))
            safety = step.safety_fr if lang == "fr" else step.safety_en
            sub = QLabel(html.escape(" · ".join(meta)) + (f"<br><span style='color:#b54708'>⚠ "
                        f"{html.escape(safety)}</span>" if safety else ""))
            sub.setObjectName("secondary")
            sub.setWordWrap(True)
            box.addWidget(sub)
            if step.measurement is not None:
                box.addLayout(self._measurement_row(step.measurement))
            self.steps_layout.addWidget(card)
        self.steps_layout.addStretch(1)
        self._live_spns = [s for s in ([template.related_spn] + list(template.related_spns)) if s is not None]
        self._update_live()
        self._update_record_enabled()

    def _measurement_row(self, spec) -> QFormLayout:
        form = QFormLayout()
        spin = QDoubleSpinBox()
        spin.setRange(NOT_MEASURED, 1.0e6)
        spin.setDecimals(3)
        spin.setValue(NOT_MEASURED)
        spin.setSpecialValueText(tr("circuit.not_measured"))
        spin.setSuffix(" " + spec.unit)
        self._spins[spec.key] = spin
        name = spec.name_fr if current_language() == "fr" else spec.name_en
        expected = self._range_text(spec.expected.value.min, spec.expected.value.max, spec.unit)
        label = QLabel(f"{html.escape(name)}<br><span style='color:#8a929c'>"
                       f"{html.escape(tr('circuit.expected', range=expected))} {self._badge(spec.expected)}</span>")
        label.setWordWrap(True)
        form.addRow(label, spin)
        return form

    def _card(self, heading: str, body_html: str) -> QFrame:
        card = QFrame()
        card.setObjectName("glassCard")
        box = QVBoxLayout(card)
        head = QLabel(f"<b>{html.escape(heading)}</b>")
        body = QLabel(body_html)
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        box.addWidget(head)
        box.addWidget(body)
        return card

    def _badge(self, sourced: Sourced) -> str:
        return badge_text(sourced.verification)

    def _safety_text(self, note: str) -> str:
        """A safety note is an i18n key when one exists, otherwise free text."""
        resolved = tr(note)
        return resolved if resolved != note else note

    @staticmethod
    def _range_text(low: float | None, high: float | None, unit: str) -> str:
        if low is not None and high is not None:
            body = f"{low:g} – {high:g} {unit}"
        elif low is not None:
            body = f"≥ {low:g} {unit}"
        elif high is not None:
            body = f"≤ {high:g} {unit}"
        else:
            return "—"
        return body.strip()

    # --- live panel ---

    def _spn_to_key(self) -> dict[int, str]:
        store = self.hub.store
        if store is None:
            return {}
        return {d.spn: d.key for d in store.catalog.all() if d.spn is not None}

    def _update_live(self) -> None:
        if not self._live_spns:
            self.live_label.clear()
            return
        store = self.hub.store
        mapping = self._spn_to_key()
        parts = []
        for spn in self._live_spns:
            key = mapping.get(spn)
            signal = store.signal(key) if (store is not None and key is not None) else None
            if signal is not None and signal.value is not None and signal.is_current:
                shown = signal.definition.display_text(signal.value)
                parts.append(tr("circuit.live", name=signal.definition.name(current_language()), value=shown))
        text = LIST_SEPARATOR.join(parts) if parts else tr("circuit.live_unavailable")
        self.live_label.setText(text)

    # --- actions ---

    def reload(self) -> None:
        errors = self.service.reload()
        self._fill_components()
        self._build_steps()
        if errors:
            self.inform(tr("circuit.reload"), "\n".join(errors))

    def _update_record_enabled(self) -> None:
        data = None
        if self.session_id is not None:
            try:
                data = self.sessions.get_session(self.session_id)
            except SessionError:
                data = None
        ready = data is not None and data.is_open and self.current_template is not None
        self.record_button.setEnabled(ready)

    def measured_values(self) -> dict[str, float | None]:
        return {key: (None if spin.value() == NOT_MEASURED else spin.value())
                for key, spin in self._spins.items()}

    def set_value(self, measurement_key: str, value: float | None) -> None:
        spin = self._spins.get(measurement_key)
        if spin is not None:
            spin.setValue(NOT_MEASURED if value is None else value)

    def record(self):
        template = self.current_template
        if template is None:
            return None
        if self.session_id is None:
            self.inform(tr("tab.circuit_assistant"), tr("circuit.needs_session"))
            return None
        try:
            result = self.service.run(self.session_id, template.key, self.measured_values(),
                                      language=current_language())
        except (CircuitServiceError, SessionError) as exc:
            self.inform(tr("tab.circuit_assistant"), str(exc))
            return None
        color = RESULT_COLORS.get(result.result, "#8a929c")
        self.summary.setHtml(
            f"<p><b style='color:{color}'>{html.escape(tr(f'test.outcome.{result.result}'))}</b></p>"
            f"<p>{html.escape(result.summary)}</p>"
            f"<p><i>{html.escape(tr('circuit.recorded'))}</i></p>")
        return result

    def start_for_spn(self, spn: int, fmi: int | None = None) -> bool:
        """Open the first template whose related SPN matches (fault detail "test this circuit")."""
        matches = self.service.templates_for_spn(spn)
        if not matches:
            self.inform(tr("tab.circuit_assistant"), tr("circuit.no_template_for_spn", spn=spn))
            return False
        index = self.component_combo.findData(matches[0].template.key)
        if index >= 0:
            self.component_combo.setCurrentIndex(index)
        return True

    def retranslate_ui(self) -> None:
        self.intro.setText(tr("circuit.intro"))
        self.session_label.setText(tr("session.label"))
        self.component_label.setText(tr("circuit.component_label"))
        self.reload_button.setText(tr("circuit.reload"))
        self.record_button.setText(tr("circuit.record"))
        self._fill_components()
        self.refresh_sessions()
        self._build_steps()
