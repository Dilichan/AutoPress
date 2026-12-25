from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

import pytest

from src.updates.download_manager import DownloadManager
from src.updates.downloader import DownloadCancelled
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


def wait_result(manager):
    deadline = monotonic() + 3

    while monotonic() < deadline:
        result = manager.poll()

        if result is not None:
            return result

        sleep(0.005)

    raise AssertionError("Download worker timeout")


def test_successful_download(tmp_path: Path, release):
    manager = DownloadManager("0.3.0", tmp_path)
    target = tmp_path / "AutoPress.exe"

    with patch(
        "src.updates.download_manager.download_secure_update",
        return_value=target,
    ):
        assert manager.start(release)
        result = wait_result(manager)

    assert result.path == target
    assert result.error is None
    assert not result.cancelled
    assert not manager.busy


def test_download_progress(tmp_path: Path, release):
    manager = DownloadManager("0.3.0", tmp_path)

    def download(release, version, cancel, progress):
        progress(512, 1024)
        return tmp_path / "AutoPress.exe"

    with patch(
        "src.updates.download_manager.download_secure_update",
        side_effect=download,
    ):
        assert manager.start(release)
        wait_result(manager)

    assert manager.progress.received == 512
    assert manager.progress.total == 1024


def test_download_error(tmp_path: Path, release):
    manager = DownloadManager("0.3.0", tmp_path)

    with patch(
        "src.updates.download_manager.download_secure_update",
        side_effect=OSError("Network unavailable"),
    ):
        assert manager.start(release)
        result = wait_result(manager)

    assert result.error == "OSError"
    assert result.path is None


def test_cancel_download(tmp_path: Path, release):
    manager = DownloadManager("0.3.0", tmp_path)

    def download(release, version, cancel, progress):
        if cancel.wait(2):
            raise DownloadCancelled("Cancelled")

        raise TimeoutError("Cancellation timeout")

    with patch(
        "src.updates.download_manager.download_secure_update",
        side_effect=download,
    ):
        assert manager.start(release)
        manager.cancel()
        result = wait_result(manager)

    assert result.cancelled
    assert result.path is None


def test_duplicate_download(tmp_path: Path, release):
    manager = DownloadManager("0.3.0", tmp_path)
    gate = Event()

    def download(release, version, cancel, progress):
        gate.wait(2)
        return tmp_path / "AutoPress.exe"

    with patch(
        "src.updates.download_manager.download_secure_update",
        side_effect=download,
    ):
        try:
            assert manager.start(release)
            assert not manager.start(release)
        finally:
            gate.set()

        wait_result(manager)


def test_closed_manager(tmp_path: Path, release):
    manager = DownloadManager("0.3.0", tmp_path)
    manager.close()

    assert not manager.start(release)
    assert manager.poll() is None
