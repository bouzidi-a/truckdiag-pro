"""Vehicle profile tab (stage 09): browse and check the vehicle profiles.

Every OEM fact shows a verification badge — **verified** (a cited public source), **workshop experience** (the
owner's own, recorded as the source) or **verify with OEM wiring diagram** (not yet verified). This is where the
owner does the project's most important review: confirm the Renault facts and fill in MAN/Volvo. Nothing here is
invented; unverified facts are shown as such, not hidden.
"""

from __future__ import annotations

import html
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.gui.tabs.network_panel import address_text
from app.i18n import current_language, tr
from app.profiles.schema import EcuEntry, Sourced, VehicleProfile, Verification
from app.services.connection import ConnectionManager
from app.services.profile_service import ProfileService

BADGE_COLORS = {
    Verification.VERIFIED: "#067647",
    Verification.WORKSHOP_EXPERIENCE: "#1f6fc4",
    Verification.REQUIRES_OEM_VERIFICATION: "#b54708",
}


def badge(verification: Verification) -> str:
    color = BADGE_COLORS[verification]
    return (f"<span style='color:{color};font-weight:bold'>[{html.escape(tr(f'profile.verify.{verification.value}'))}]"
            "</span>")


def fact(label: str, sourced: Sourced) -> str:
    value = sourced.value
    if value in (None, "", (), []):
        shown = tr("profile.not_set")
    elif isinstance(value, (list, tuple)):
        shown = ", ".join(str(v) for v in value) or tr("profile.not_set")
    else:
        shown = str(value)
    return (f"<p><b>{html.escape(label)}:</b> {html.escape(shown)} {badge(sourced.verification)}"
            f"<br><span style='color:#8a929c'>{html.escape(tr('profile.source', source=sourced.source))}</span></p>")


class VehicleProfileTab(QWidget):
    def __init__(
        self,
        service: ProfileService,
        manager: ConnectionManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.manager = manager
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)

        self.list = QListWidget()
        self.list.setMaximumWidth(280)
        self.list.currentItemChanged.connect(lambda *_: self.show_profile())
        self.reload_button = QPushButton()
        self.reload_button.clicked.connect(self.reload)
        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_yaml)
        left = QVBoxLayout()
        left.addWidget(self.list, 1)
        left.addWidget(self.reload_button)
        left.addWidget(self.open_button)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.intro.setObjectName("secondary")
        self.details = QTextBrowser()
        self.details.setOpenExternalLinks(False)
        right = QVBoxLayout()
        right.addWidget(self.intro)
        right.addWidget(self.details, 1)

        layout = QHBoxLayout(self)
        layout.addLayout(left)
        layout.addLayout(right, 1)
        self.refresh_list()
        self.retranslate_ui()

    # --- data ---

    def refresh_list(self) -> None:
        current = self.list.currentItem().data(Qt.ItemDataRole.UserRole) if self.list.currentItem() else None
        self.list.clear()
        for loaded in self.service.profiles():
            label = f"{loaded.profile.brand} {loaded.profile.model_family}"
            if loaded.is_user:
                label += " " + tr("profile.user_tag")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, loaded.profile.key)
            self.list.addItem(item)
            if loaded.profile.key == current:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)

    def _selected_key(self) -> str | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def reload(self) -> None:
        errors = self.service.reload()
        self.refresh_list()
        self.show_profile()
        if errors:
            self.inform(tr("profile.reload"), tr("profile.reload_errors", errors="\n".join(errors)))

    def open_yaml(self) -> None:
        key = self._selected_key()
        loaded = self.service.loaded(key) if key else None
        if loaded is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(loaded.path)))

    def show_profile(self) -> None:
        key = self._selected_key()
        profile = self.service.profile(key) if key else None
        if profile is None:
            self.details.clear()
            return
        self.details.setHtml(self._profile_html(profile))

    def _profile_html(self, profile: VehicleProfile) -> str:
        lang = current_language()
        parts = [f"<h2>{html.escape(profile.brand)} {html.escape(profile.model_family)}</h2>"]
        if profile.supported_years:
            parts.append(f"<p>{html.escape(tr('profile.years', years=profile.supported_years))}</p>")
        if profile.has_unverified_facts:
            parts.append(f"<p style='color:{BADGE_COLORS[Verification.REQUIRES_OEM_VERIFICATION]}'>"
                         f"<b>{html.escape(tr('profile.has_unverified'))}</b></p>")
        if profile.engine_families:
            parts.append(f"<h3>{tr('profile.engines')}</h3>")
            parts.extend(fact(tr("profile.engine"), e) for e in profile.engine_families)

        parts.append(f"<h3>{tr('profile.ecus')}</h3>")
        parts.append(self._ecu_html(profile))

        parts.append(f"<h3>{tr('profile.connector')}</h3>")
        c = profile.connector
        parts.append(fact(tr("profile.connector_type"), c.connector_id))
        parts.append(fact(tr("profile.location"), c.location))
        parts.append(fact(tr("profile.primary_channel"), c.primary_channel))
        parts.append(fact(tr("profile.secondary_channels"), c.secondary_channels))
        parts.append(fact(tr("profile.bitrate"), c.typical_bitrate))
        parts.append(fact(tr("profile.cables"), c.adapter_cable_ids))
        parts.append(fact(tr("profile.ignition"), c.ignition_requirement))
        parts.append(fact(tr("profile.oem_differences"), c.oem_differences))

        parts.append(f"<h3>{tr('profile.can')}</h3>")
        parts.append(fact(tr("profile.buses"), profile.can_topology.buses))
        parts.append(fact(tr("profile.bitrates"), profile.can_topology.bitrates))
        parts.append(fact(tr("profile.gateway"), profile.can_topology.gateway_notes))

        if profile.live_parameters:
            names = ", ".join(tr(f"signal.{k}") if tr(f"signal.{k}") != f"signal.{k}" else k
                              for k in profile.live_parameters)
            parts.append(f"<h3>{tr('profile.live')}</h3><p>{html.escape(names)}</p>")

        if profile.workflows:
            parts.append(f"<h3>{tr('profile.workflows')}</h3>")
            for wf in profile.workflows:
                checks = wf.checks_fr if lang == "fr" else wf.checks_en
                items = "".join(f"<li>{html.escape(c)}</li>" for c in checks)
                parts.append(f"<p><b>{html.escape(wf.name_fr if lang == 'fr' else wf.name_en)}</b> "
                             f"{badge(wf.verification)}</p><ul>{items}</ul>")

        if profile.documentation_references:
            refs = "".join(f"<li>{html.escape(r)}</li>" for r in profile.documentation_references)
            parts.append(f"<h3>{tr('profile.references')}</h3><ul>{refs}</ul>")
        return "".join(parts)

    def _ecu_html(self, profile: VehicleProfile) -> str:
        discovery = self.manager.discovery
        found = {e.source_address for e in discovery.snapshot()} if discovery is not None else set()
        comparison = self.service.compare_ecus(profile, found) if found else None
        rows = []
        for entry in profile.ecus:
            name = entry.name_fr if current_language() == "fr" else entry.name_en
            sa = entry.expected_sa.value
            sa_text = address_text(sa) if sa is not None else tr("profile.sa_unknown")
            opt = " · " + tr("profile.optional") if entry.optional else ""
            status = ""
            if comparison is not None and sa is not None:
                if sa in found:
                    status = f" · <span style='color:#067647'>{tr('profile.found')}</span>"
                elif not entry.optional:
                    status = f" · <span style='color:#b42318'>{tr('profile.missing')}</span>"
            rows.append(f"<li>{html.escape(name)} — {sa_text}{opt} {badge(entry.expected_sa.verification)}{status}</li>")
        html_out = f"<ul>{''.join(rows)}</ul>"
        if comparison is not None and comparison.unexpected:
            extra = ", ".join(address_text(sa) for sa in comparison.unexpected)
            html_out += f"<p>{html.escape(tr('profile.unexpected', addresses=extra))}</p>"
        return html_out

    def retranslate_ui(self) -> None:
        self.reload_button.setText(tr("profile.reload"))
        self.open_button.setText(tr("profile.open_yaml"))
        self.intro.setText(tr("profile.intro"))
        self.show_profile()
