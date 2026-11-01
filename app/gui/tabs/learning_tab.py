"""Learning mode tab (stage 05): practise a diagnosis on a simulated training truck, with no risk to a vehicle.

1. Pick a scenario and read its objectives. 2. Start it: the simulator is armed with the scenario (refused while a
real adapter is connected). 3. Connect to the simulator with the normal wizard and diagnose with the normal tabs —
some scenarios start with a connection problem. 4. Answer "what did you find / what would you test next", then
compare with the expected findings. Hints can be revealed one by one; attempts are stored locally.
"""

from __future__ import annotations

import html
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.gui.design.glass import GlassCard
from app.gui.widgets.sim_control import SimControlPanel
from app.i18n import current_language, tr
from app.services.training import AttemptData, TrainingRefusedError, TrainingService
from app.simulation.scenario import Scenario

REFRESH_MS = 500


def _items(title: str, items: list[str]) -> str:
    if not items:
        return ""
    return f"<h4>{html.escape(title)}</h4><ul>" + "".join(f"<li>{html.escape(i)}</li>" for i in items) + "</ul>"


class LearningTab(QWidget):
    def __init__(
        self,
        training: TrainingService,
        disconnect: Callable[[], None],
        on_change: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.training = training
        self._disconnect = disconnect
        self._on_change = on_change or (lambda: None)
        self.hints_shown = 0
        self.last_attempt: AttemptData | None = None
        #: Yes/no question; tests replace it.
        self.confirm: Callable[[str, str], bool] = (
            lambda title, text: QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes)
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)

        self.list = QListWidget()
        for scenario in training.scenarios():
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, scenario.scenario_id)
            self.list.addItem(item)
        self.list.currentItemChanged.connect(lambda *_: self.show_scenario())
        self.list.setMinimumWidth(260)
        self.list.setWordWrap(True)

        self.details = QTextBrowser()
        self.start_button = QPushButton()
        self.start_button.setProperty("primary", True)
        self.start_button.clicked.connect(self.start_selected)
        self.stop_button = QPushButton()
        self.stop_button.clicked.connect(self.stop)
        self.state_label = QLabel()
        self.state_label.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        buttons.addStretch(1)

        self.found_label, self.next_label = QLabel(), QLabel()
        self.found_edit, self.next_edit = QPlainTextEdit(), QPlainTextEdit()
        for edit in (self.found_edit, self.next_edit):
            edit.setMaximumHeight(90)
        self.hint_button = QPushButton()
        self.hint_button.clicked.connect(self.show_hint)
        self.finish_button = QPushButton()
        self.finish_button.setProperty("primary", True)
        self.finish_button.clicked.connect(self.finish)
        self.feedback = QTextBrowser()
        answer_buttons = QHBoxLayout()
        answer_buttons.addWidget(self.hint_button)
        answer_buttons.addStretch(1)
        answer_buttons.addWidget(self.finish_button)

        self.answers_card = GlassCard()
        answers = QVBoxLayout(self.answers_card)
        answers.addWidget(self.found_label)
        answers.addWidget(self.found_edit)
        answers.addWidget(self.next_label)
        answers.addWidget(self.next_edit)
        answers.addLayout(answer_buttons)
        answers.addWidget(self.feedback, 1)

        self.sim_control = SimControlPanel(lambda: self.training.runner if self._sim_connected() else None,
                                           training.manager.audit)

        middle = QWidget()
        middle_layout = QVBoxLayout(middle)
        middle_layout.setContentsMargins(0, 0, 0, 0)
        middle_layout.addWidget(self.details, 2)
        middle_layout.addLayout(buttons)
        middle_layout.addWidget(self.state_label)
        middle_layout.addWidget(self.answers_card, 3)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.list)
        self.splitter.addWidget(middle)
        self.splitter.addWidget(self.sim_control)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setStretchFactor(2, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        if self.list.count():
            self.list.setCurrentRow(0)
        self.retranslate_ui()

    # --- state ---

    @property
    def language(self) -> str:
        return current_language()

    def selected(self) -> Scenario | None:
        item = self.list.currentItem()
        return self.training.scenario(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _sim_connected(self) -> bool:
        info = self.training.manager.info
        return info is not None and info.is_simulation

    def show_scenario(self) -> None:
        scenario = self.selected()
        if scenario is None:
            self.details.clear()
            return
        lang = self.language
        attempts = len(self.training.attempts(scenario.scenario_id))
        text = (f"<h3>{html.escape(scenario.title.text(lang))}</h3>"
                f"<p>{html.escape(scenario.description.text(lang))}</p>"
                f"<p><i>{html.escape(scenario.truck.text(lang))}</i></p>"
                + _items(tr("learning.objectives"), [o.text(lang) for o in scenario.objectives])
                + f"<p>{html.escape(tr('learning.attempts', count=attempts))}</p>")
        self.details.setHtml(text)

    def refresh(self) -> None:
        active = self.training.active
        running = active is not None
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.hint_button.setEnabled(running and self.hints_shown < len(active.hints if active else ()))
        self.finish_button.setEnabled(running and self.training.attempt_id is not None)
        if not running:
            self.state_label.setText(tr("learning.state.idle"))
        elif self._sim_connected():
            self.state_label.setText(tr("learning.state.running", title=active.title.text(self.language)))
        else:
            self.state_label.setText(tr("learning.state.armed", title=active.title.text(self.language)))
        if active is not None:
            self.sim_control.set_ecus([e.key for e in active.ecus])
        self.sim_control.refresh()

    # --- actions ---

    def start_selected(self) -> bool:
        scenario = self.selected()
        if scenario is None:
            return False
        info = self.training.manager.info
        if info is not None and info.is_simulation:
            if not self.confirm(tr("learning.title"), tr("learning.confirm_disconnect")):
                return False
            self._disconnect()
        try:
            self.training.start(scenario.scenario_id)
        except TrainingRefusedError:
            self.inform(tr("learning.title"), tr("learning.refused_real"))
            return False
        self.hints_shown = 0
        self.found_edit.clear()
        self.next_edit.clear()
        self.feedback.setHtml(f"<p>{html.escape(tr('learning.started_help'))}</p>")
        self.refresh()
        self._on_change()
        return True

    def show_hint(self) -> str | None:
        active = self.training.active
        if active is None or self.hints_shown >= len(active.hints):
            return None
        hint = active.hints[self.hints_shown].text(self.language)
        self.hints_shown += 1
        self.training.record_hint()
        self.feedback.append(f"<p><b>{html.escape(tr('learning.hint', number=self.hints_shown))}</b> "
                             f"{html.escape(hint)}</p>")
        self.refresh()
        return hint

    def finish(self) -> AttemptData | None:
        active = self.training.active
        if active is None:
            return None
        attempt = self.training.finish(self.found_edit.toPlainText(), self.next_edit.toPlainText())
        self.last_attempt = attempt
        lang = self.language
        self.feedback.setHtml(
            f"<p>{html.escape(tr('learning.saved', id=attempt.id))}</p>"
            + _items(tr("learning.your_answer"), [a for a in (attempt.answers["found"], attempt.answers["next_tests"]) if a])
            + _items(tr("learning.expected"), [f.text(lang) for f in active.expected_findings])
            + _items(tr("learning.hints"), [h.text(lang) for h in active.hints])
        )
        self.show_scenario()
        self.refresh()
        return attempt

    def stop(self) -> None:
        if self._sim_connected():
            self._disconnect()
        self.training.stop()
        self.refresh()
        self._on_change()

    def retranslate_ui(self) -> None:
        for index in range(self.list.count()):
            item = self.list.item(index)
            item.setText(self.training.scenario(item.data(Qt.ItemDataRole.UserRole)).title.text(self.language))
        self.start_button.setText(tr("learning.start"))
        self.stop_button.setText(tr("learning.stop"))
        self.found_label.setText(tr("learning.found"))
        self.next_label.setText(tr("learning.next"))
        self.hint_button.setText(tr("learning.show_hint"))
        self.finish_button.setText(tr("learning.finish"))
        self.sim_control.retranslate_ui()
        self.show_scenario()
        self.refresh()
