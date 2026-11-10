"""Stage 09 GUI: the Vehicle profile tab shows facts with verification badges; vehicle dialog suggests a profile."""

from app.gui.dialogs.session_dialogs import VehicleDialog
from app.gui.main_window import MainWindow
from app.gui.tabs.vehicle_profile_tab import VehicleProfileTab


def test_profile_tab_shows_badges_and_reloads(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    tab = window.tab_widgets["vehicle_profile"]
    assert isinstance(tab, VehicleProfileTab)
    assert tab.list.count() == 4  # renault, 2 MAN, volvo
    for index in range(tab.list.count()):
        if tab.list.item(index).data(256) == "renault_premium_lander":
            tab.list.setCurrentRow(index)
    html = tab.details.toHtml()
    assert "Renault" in html and "Expected ECUs" in html
    assert "verify with OEM wiring diagram" in html  # unverified connector facts shown honestly
    assert "Engine #1" in html
    tab.reload()  # no error dialog
    window.apply_settings_change({"language": "fr"})
    tab.retranslate_ui()
    assert tab.reload_button.text() == "Recharger les profils"


def test_vehicle_dialog_suggests_profile(qtbot, context):
    dialog = VehicleDialog(context.sessions, profiles=context.profiles_lib)
    qtbot.addWidget(dialog)
    dialog.make_edit.setText("Renault")
    dialog.model_edit.setText("Premium Lander 440")
    assert dialog.profile_combo.currentData() == "renault_premium_lander"
    dialog.save()
    vehicle = dialog.result_vehicle
    assert context.profiles_lib.profile_for_vehicle(vehicle.id).key == "renault_premium_lander"
