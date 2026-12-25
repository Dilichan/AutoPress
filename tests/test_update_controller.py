from pathlib import Path
from unittest.mock import patch

import pytest

from src.ui.update_controller import UpdateController
from src.updates.download_manager import DownloadResult
from src.updates.models import ReleaseAsset, ReleaseInfo


@pytest.fixture
def release():
    return ReleaseInfo(
        version="0.4.0",
        title="AutoPress",
        notes="Test release",
        executable=ReleaseAsset("AutoPress.exe", "", 1024),
        manifest=ReleaseAsset("update.json", "", 256),
        signature=ReleaseAsset("update.sig", "", 64),
    )


@pytest.fixture
def controller(qtbot, tmp_path: Path):
    instance = UpdateController("0.3.0", tmp_path)

    yield instance

    with patch("src.ui.update_controller.discard_update"):
        instance.close()


def test_initial_state(controller):
    assert not controller.active
    assert controller.dialog is None


def test_offer_update(controller, release):
    assert controller.offer(release)
    assert controller.active
    assert controller.dialog is not None
    assert controller.dialog.isVisible()


def test_duplicate_offer(controller, release):
    assert controller.offer(release)
    assert not controller.offer(release)


def test_postpone_update(controller, release):
    controller.offer(release)
    controller.dialog.later_button.click()

    assert controller.dialog is None
    assert not controller.active


def test_download_disabled(controller, release):
    controller.offer(release)

    with patch.object(controller.manager, "start") as start:
        controller.start_download()

    start.assert_not_called()
    assert controller.dialog.heading.text() == "Ошибка обновления"


def test_cancel_dialog(controller, release):
    controller.offer(release)
    controller.cancel()

    assert controller.dialog is None
    assert not controller.active


def test_successful_download(controller, release, tmp_path):
    controller.offer(release)

    target = tmp_path / ("update-" + "a" * 32 + ".part")

    with patch.object(
        controller.manager,
        "poll",
        return_value=DownloadResult(path=target),
    ):
        controller.poll()

    assert controller.downloaded_path == target
    assert controller.dialog.progress.value() == 100
    assert controller.dialog.update_button.isEnabled()


def test_download_failure(controller, release):
    controller.offer(release)

    with patch.object(
        controller.manager,
        "poll",
        return_value=DownloadResult(error="OSError"),
    ):
        controller.poll()

    assert controller.dialog.heading.text() == "Ошибка обновления"
    assert controller.dialog.update_button.isEnabled()


def test_cancelled_download(controller, release):
    controller.offer(release)

    with patch.object(
        controller.manager,
        "poll",
        return_value=DownloadResult(cancelled=True),
    ):
        controller.poll()

    assert controller.dialog.status.text() == "Скачивание отменено."


def test_closed_controller(controller, release):
    controller.close()

    assert not controller.offer(release)
    assert not controller.timer.isActive()
    assert not controller.active


def test_successful_installation(controller, release, tmp_path):
    controller.allow_download = True
    controller.offer(release)

    target = tmp_path / ("update-" + "a" * 32 + ".part")
    controller.downloaded_path = target
    controller.dialog.set_ready()

    with (
        patch("src.ui.update_controller.request_installation") as install,
        patch("src.ui.update_controller.QCoreApplication.quit") as quit_app,
    ):
        controller.dialog.update_button.click()

    install.assert_called_once_with(target, release.version)
    quit_app.assert_called_once()
    assert controller.downloaded_path is None


def test_installation_failure(controller, release, tmp_path):
    controller.allow_download = True
    controller.offer(release)

    target = tmp_path / ("update-" + "b" * 32 + ".part")
    controller.downloaded_path = target
    controller.dialog.set_ready()

    with (
        patch(
            "src.ui.update_controller.request_installation",
            side_effect=RuntimeError("Installation failed"),
        ),
        patch("src.ui.update_controller.QCoreApplication.quit") as quit_app,
    ):
        controller.dialog.update_button.click()

    quit_app.assert_not_called()
    assert controller.downloaded_path is None
    assert controller.dialog.heading.text() == "Ошибка обновления"
    assert not controller.dialog.update_button.isEnabled()
    assert controller.dialog.later_button.isEnabled()


def test_installation_disabled(controller, release, tmp_path):
    controller.offer(release)

    target = tmp_path / ("update-" + "c" * 32 + ".part")
    controller.downloaded_path = target

    with patch("src.ui.update_controller.request_installation") as install:
        controller.start_installation()

    install.assert_not_called()
    assert controller.downloaded_path == target
