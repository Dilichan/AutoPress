import hashlib
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from threading import Event

import pytest

from src.updates import secure_downloader
from src.updates.downloader import DownloadCancelled
from src.updates.manifest import UpdateManifest
from src.updates.models import ReleaseAsset, ReleaseInfo
from src.updates.verification import UpdateVerificationError

PAYLOAD = b"AutoPress test executable"


@pytest.fixture
def environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    directory = tmp_path / "updates"
    directory.mkdir()

    manifest = UpdateManifest(
        version="0.4.0",
        size=len(PAYLOAD),
        sha256=hashlib.sha256(PAYLOAD).hexdigest(),
    )

    data = manifest.model_dump_json().encode()
    signature = b"x" * 64

    release = ReleaseInfo(
        version="0.4.0",
        title="Test",
        notes="",
        executable=ReleaseAsset("AutoPress.exe", "exe", len(PAYLOAD)),
        manifest=ReleaseAsset("update.json", "manifest", len(data)),
        signature=ReleaseAsset("update.sig", "signature", 64),
    )

    @contextmanager
    def storage():
        yield tmp_path, {"updates": 1}

    def download_bytes(url, size, limit, cancel):
        return data if url == "manifest" else signature

    opened = {}

    def create(parent, name):
        file = (directory / name).open("x+b")
        opened[file.fileno()] = directory / name
        return file

    deleted = []

    def delete(handle):
        deleted.append(opened[handle])

    monkeypatch.setattr(secure_downloader, "open_update_storage", storage)
    monkeypatch.setattr(secure_downloader, "download_bytes", download_bytes)
    monkeypatch.setattr(secure_downloader, "verify_manifest", lambda *args: manifest)
    monkeypatch.setattr(secure_downloader, "open_relative_binary_file", create)
    monkeypatch.setattr(secure_downloader, "validate_file_handle", lambda handle: None)
    monkeypatch.setattr(secure_downloader.msvcrt, "get_osfhandle", lambda fd: fd)
    monkeypatch.setattr(secure_downloader, "mark_file_for_deletion", delete)
    monkeypatch.setattr(secure_downloader, "open_download", lambda url: BytesIO(PAYLOAD))

    return release, directory, deleted


def test_successful_download(environment):
    release, directory, deleted = environment

    path = secure_downloader.download_secure_update(release, "0.3.0", Event())

    assert path.read_bytes() == PAYLOAD
    assert path.suffix == ".part"
    assert len(list(directory.iterdir())) == 3
    assert not deleted


def test_corrupted_download(environment, monkeypatch):
    release, directory, deleted = environment

    monkeypatch.setattr(
        secure_downloader,
        "open_download",
        lambda url: BytesIO(b"x" * len(PAYLOAD)),
    )

    with pytest.raises(UpdateVerificationError):
        secure_downloader.download_secure_update(release, "0.3.0", Event())

    assert len(deleted) == 1


def test_incomplete_download(environment, monkeypatch):
    release, directory, deleted = environment

    monkeypatch.setattr(
        secure_downloader,
        "open_download",
        lambda url: BytesIO(PAYLOAD[:-1]),
    )

    with pytest.raises(UpdateVerificationError):
        secure_downloader.download_secure_update(release, "0.3.0", Event())

    assert len(deleted) == 1


def test_cancelled_download(environment):
    release, directory, deleted = environment
    cancel = Event()

    def progress(received, total):
        cancel.set()

    with pytest.raises(DownloadCancelled):
        secure_downloader.download_secure_update(release, "0.3.0", cancel, progress)

    assert len(deleted) == 1


def test_network_failure(environment, monkeypatch):
    release, directory, deleted = environment

    def fail(url):
        raise OSError("Network failure")

    monkeypatch.setattr(secure_downloader, "open_download", fail)

    with pytest.raises(OSError):
        secure_downloader.download_secure_update(release, "0.3.0", Event())

    assert len(deleted) == 1


def test_download_progress(environment):
    release, directory, deleted = environment
    progress = []

    secure_downloader.download_secure_update(
        release,
        "0.3.0",
        Event(),
        lambda received, total: progress.append((received, total)),
    )

    assert progress[-1] == (len(PAYLOAD), len(PAYLOAD))
