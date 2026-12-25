from PySide6.QtWidgets import QApplication

from src.storage.settings import AppSettings
from src.ui.settings_dialog import SettingsDialog
from src.ui.tray import ApplicationTray
from src.version import APP_VERSION


def test_settings_dialog_displays_version(qapp: QApplication) -> None:
    dialog = SettingsDialog(AppSettings())
    try:
        assert APP_VERSION in dialog.windowTitle()
    finally:
        dialog.close()
        dialog.deleteLater()


def test_tray_displays_version(qapp: QApplication, tmp_path) -> None:
    tray = ApplicationTray(lambda action: None, tmp_path)
    try:
        assert APP_VERSION in tray.tray.toolTip()
        assert any(
            action.text() == f"AutoPress {APP_VERSION}"
            for action in tray.menu.actions()
        )
    finally:
        tray.close()
        tray.deleteLater()
