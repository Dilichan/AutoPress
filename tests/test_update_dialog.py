import pytest

from src.ui.update_dialog import UpdateDialog
from src.updates.models import ReleaseAsset, ReleaseInfo


@pytest.fixture
def release():
    return ReleaseInfo(
        version="0.4.0",
        title="AutoPress 0.4.0",
        notes="Test release",
        executable=ReleaseAsset("AutoPress.exe", "", 1024),
        manifest=ReleaseAsset("update.json", "", 256),
        signature=ReleaseAsset("update.sig", "", 64),
    )


@pytest.fixture
def dialog(qtbot, release):
    window = UpdateDialog(release, "0.3.0")
    qtbot.addWidget(window)
    return window


def test_initial_state(dialog):
    assert dialog.update_button.isEnabled()
    assert dialog.update_button.text() == "Обновить"
    assert dialog.later_button.text() == "Позже"
    assert dialog.progress.isHidden()


def test_downloading_state(dialog):
    dialog.set_downloading()

    assert not dialog.update_button.isEnabled()
    assert dialog.later_button.text() == "Отмена"
    assert not dialog.progress.isHidden()
    assert dialog.progress.maximum() == 0


def test_download_progress(dialog):
    dialog.set_downloading()
    dialog.set_progress(512, 1024)

    assert dialog.progress.value() == 50
    assert dialog.progress.maximum() == 100


def test_ready_state(dialog):
    dialog.set_ready()

    assert dialog.progress.value() == 100
    assert dialog.update_button.text() == "Установить"
    assert not dialog.update_button.isEnabled()


def test_error_state(dialog):
    dialog.set_error("Test error")

    assert dialog.update_button.isEnabled()
    assert dialog.update_button.text() == "Повторить"
    assert dialog.status.text() == "Test error"
    assert dialog.progress.isHidden()


def test_release_notes_are_plain_text(qtbot, release):
    from dataclasses import replace

    release = replace(release, notes="<b>Test</b>")
    dialog = UpdateDialog(release, "0.3.0")
    qtbot.addWidget(dialog)

    assert dialog.notes.toPlainText() == "<b>Test</b>"


def test_later_button(qtbot, dialog):
    with qtbot.waitSignal(dialog.rejected, timeout=1000):
        dialog.later_button.click()
