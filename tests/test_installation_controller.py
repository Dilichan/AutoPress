from collections.abc import Iterator
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

import pytest
from pytestqt.qtbot import QtBot

from src.core.runtime import SingleInstance
from src.storage.settings import AppSettings, SettingsStorage
from src.ui import installation_controller
from src.ui.installation_controller import InstallationController
from src.ui.settings_dialog import SettingsDialog
from src.updates.downloader import DownloadCancelled
from src.updates.installation_options import InstallationOptions


@pytest.fixture
def portable(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[
    InstallationController
]:
    monkeypatch.setattr(
        installation_controller, "managed_executable", lambda: tmp_path / "AutoPress.exe",
    )
    controller = InstallationController(tmp_path, can_install=True, can_remove=False)
    yield controller
    controller.cancel()
    controller.close()


def test_declining_offers_again_after_restart(portable: InstallationController, tmp_path: Path):
    portable.offer_at_startup([])
    dialog = portable.dialog
    assert dialog is not None
    portable.offer_at_startup([])
    assert portable.dialog is dialog
    dialog.continue_button.click()
    assert portable.dialog is None

    restarted = InstallationController(tmp_path, can_install=True, can_remove=False)
    try:
        restarted.offer_at_startup([])
        assert restarted.dialog is not None
    finally:
        restarted.cancel()
        restarted.close()


def test_skip_persists_and_settings_can_enable_offer(
    portable: InstallationController, tmp_path: Path, qtbot: QtBot,
):
    portable.offer_at_startup([])
    assert portable.dialog is not None
    portable.dialog.skip_offer.setChecked(True)
    portable.dialog.continue_button.click()

    restarted = InstallationController(tmp_path, can_install=True, can_remove=False)
    try:
        restarted.offer_at_startup([])
        assert not restarted.active
        restarted.offer()
        assert restarted.dialog is not None
        restarted.dialog.continue_button.click()

        settings = SettingsDialog(AppSettings())
        qtbot.addWidget(settings)
        settings.set_installation_state(
            installed=False, can_install=True, can_remove=False, offer_on_startup=False,
        )
        settings.offer_installation_changed.connect(restarted.set_offer_on_startup)
        settings.offer_installation.setChecked(True)
        assert restarted.preferences_store.load().offer_installation
        restarted.offer_at_startup([])
        assert restarted.dialog is not None
    finally:
        restarted.cancel()
        restarted.close()


@pytest.mark.parametrize(
    "arguments", [["--installed-launch", "id"], ["--confirm-update", "id"], ["--uninstall-helper"]],
)
def test_service_launch_never_offers_installation(portable: InstallationController, arguments):
    portable.offer_at_startup(arguments)
    assert not portable.active


def test_installed_never_offers_and_uses_same_profile(qtbot: QtBot, tmp_path: Path):
    store = SettingsStorage(tmp_path / "settings.json")
    settings = AppSettings(repeat_playback=True)
    store.save(settings)
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    recording = recordings / "existing.json"
    recording.write_bytes(b"existing macro")

    installed = InstallationController(tmp_path, can_install=False, can_remove=True)
    try:
        installed.offer_at_startup([])
        assert not installed.active
        assert store.load() == settings
        assert recording.read_bytes() == b"existing macro"
    finally:
        installed.close()


def test_installation_passes_only_checked_options(portable: InstallationController, qtbot: QtBot):
    portable.offer()
    dialog = portable.dialog
    assert dialog is not None
    assert dialog.start_menu.isChecked()
    assert not dialog.desktop.isChecked()
    assert not dialog.autostart.isChecked()
    dialog.start_menu.setChecked(False)
    dialog.desktop.setChecked(True)
    dialog.autostart.setChecked(True)
    with patch.object(
        installation_controller, "install_and_launch", side_effect=DownloadCancelled,
    ) as install:
        dialog.install_button.click()
        qtbot.waitUntil(lambda: not dialog.busy)
    assert install.call_args.args[1] == InstallationOptions.DESKTOP | InstallationOptions.AUTOSTART


def test_shared_single_instance_lock(qtbot: QtBot, tmp_path: Path):
    portable = SingleInstance(tmp_path)
    installed = SingleInstance(tmp_path)
    assert portable.acquire()
    try:
        assert not installed.acquire()
        assert installed.occupied()
    finally:
        portable.release()

    assert installed.acquire(100)
    installed.release()


def test_installation_error_allows_retry_and_continuing(
    portable: InstallationController, qtbot: QtBot,
):
    portable.offer()
    dialog = portable.dialog
    assert dialog is not None
    install = Mock(side_effect=[OSError("offline"), OSError("denied")])
    with patch.object(installation_controller, "install_and_launch", install):
        for _ in range(2):
            dialog.install_button.click()
            qtbot.waitUntil(lambda: not dialog.busy)
            assert dialog.install_button.isEnabled()
            assert "Не удалось установить" in dialog.status.text()
    assert install.call_count == 2
    dialog.continue_button.click()
    assert not portable.active


def test_cancelling_installation_keeps_portable_open(
    portable: InstallationController, qtbot: QtBot,
):
    def install(cancel: Event, _options: InstallationOptions) -> None:
        assert cancel.wait(2)
        raise DownloadCancelled

    portable.offer()
    dialog = portable.dialog
    assert dialog is not None
    with patch.object(installation_controller, "install_and_launch", install):
        dialog.install_button.click()
        dialog.continue_button.click()
        qtbot.waitUntil(lambda: not dialog.busy)
        assert portable.dialog is dialog
        assert "Установка отменена" in dialog.status.text()


def test_successful_handoff_closes_portable(portable: InstallationController, qtbot: QtBot):
    portable.offer()
    assert portable.dialog is not None
    with (
        patch.object(installation_controller, "install_and_launch"),
        patch.object(installation_controller.QCoreApplication, "quit") as quit_application,
    ):
        portable.dialog.install_button.click()
        qtbot.waitUntil(lambda: not portable.active)
        quit_application.assert_called_once_with()
