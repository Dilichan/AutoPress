from pathlib import Path
from threading import Event
from time import monotonic, sleep

from src.updates import download_manager
from src.updates.download_manager import DownloadManager
from src.updates.models import ReleaseAsset, ReleaseInfo


def make_release() -> ReleaseInfo:
    return ReleaseInfo(
        version="0.4.0",
        title="Test update",
        notes="",
        executable=ReleaseAsset("AutoPress.exe", "exe", 100),
        manifest=ReleaseAsset("update.json", "manifest", 100),
        signature=ReleaseAsset("update.sig", "signature", 64),
    )


def test_cancel_completed_download(tmp_path, monkeypatch):
    started = Event()
    deleted: list[str] = []
    path = tmp_path / ("update-" + "a" * 32 + ".part")

    def download(release, version, cancel, progress):
        started.set()
        assert cancel.wait(2)
        return path

    monkeypatch.setattr(download_manager, "download_secure_update", download)
    monkeypatch.setattr(download_manager, "discard_update", deleted.append)

    manager = DownloadManager("0.3.0", tmp_path)

    try:
        assert manager.start(make_release())
        assert started.wait(2)

        manager.cancel()

        deadline = monotonic() + 3

        while monotonic() < deadline:
            result = manager.poll()

            if result is not None:
                assert result.cancelled
                assert result.path is None
                assert deleted == [path.name]
                return

            sleep(0.01)

        raise AssertionError("Download worker timeout")

    finally:
        manager.close()


def test_close_discards_pending_result(tmp_path, monkeypatch):
    deleted: list[str] = []
    path = tmp_path / ("update-" + "b" * 32 + ".part")

    monkeypatch.setattr(
        download_manager,
        "download_secure_update",
        lambda *args: path,
    )
    monkeypatch.setattr(download_manager, "discard_update", deleted.append)

    manager = DownloadManager("0.3.0", tmp_path)

    try:
        assert manager.start(make_release())

        worker = manager._worker
        assert worker is not None

        worker.join(timeout=2)
        assert not worker.is_alive()

        manager.close()

        assert not manager.busy
        assert deleted == [path.name]

    finally:
        manager.close()


def test_closed_manager_rejects_download(tmp_path: Path):
    manager = DownloadManager("0.3.0", tmp_path)

    manager.close()

    assert not manager.start(make_release())
    assert not manager.busy
