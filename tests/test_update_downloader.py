import hashlib
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.updates import verification
from src.updates.downloader import DownloadCancelled, download_update
from src.updates.manifest import UpdateManifest
from src.updates.models import ReleaseAsset, ReleaseInfo
from src.updates.verification import UpdateVerificationError

PAYLOAD = b"AutoPress executable test payload"
BASE_URL = "https://github.com/Dilichan/AutoPress/releases/download/v0.4.0"


@pytest.fixture
def release_data(monkeypatch):
    key = Ed25519PrivateKey.generate()

    monkeypatch.setattr(
        verification,
        "PUBLIC_KEY_HEX",
        key.public_key().public_bytes_raw().hex(),
    )

    manifest = UpdateManifest(
        version="0.4.0",
        size=len(PAYLOAD),
        sha256=hashlib.sha256(PAYLOAD).hexdigest(),
    )

    data = manifest.model_dump_json().encode("utf-8")
    signature = key.sign(data)

    release = ReleaseInfo(
        version="0.4.0",
        title="AutoPress 0.4.0",
        notes="Test release",
        executable=ReleaseAsset(
            "AutoPress.exe",
            f"{BASE_URL}/AutoPress.exe",
            len(PAYLOAD),
        ),
        manifest=ReleaseAsset(
            "update.json",
            f"{BASE_URL}/update.json",
            len(data),
        ),
        signature=ReleaseAsset(
            "update.sig",
            f"{BASE_URL}/update.sig",
            len(signature),
        ),
    )

    responses = {
        release.manifest.url: data,
        release.signature.url: signature,
        release.executable.url: PAYLOAD,
    }

    return release, responses


def test_successful_download(tmp_path: Path, release_data):
    release, responses = release_data
    progress = []

    with patch(
        "src.updates.downloader.open_download",
        side_effect=lambda url: BytesIO(responses[url]),
    ) as network:
        target = download_update(
            release,
            "0.3.0",
            tmp_path,
            Event(),
            lambda received, total: progress.append((received, total)),
        )

    assert target.read_bytes() == PAYLOAD
    assert target.name == "AutoPress.exe"
    assert (target.parent / "update.json").is_file()
    assert (target.parent / "update.sig").is_file()
    assert not (target.parent / "AutoPress.exe.part").exists()
    assert progress[-1] == (len(PAYLOAD), len(PAYLOAD))
    assert network.call_count == 3


def test_invalid_signature_blocks_executable(tmp_path: Path, release_data):
    release, responses = release_data
    responses[release.signature.url] = b"x" * 64

    with patch(
        "src.updates.downloader.open_download",
        side_effect=lambda url: BytesIO(responses[url]),
    ) as network:
        with pytest.raises(UpdateVerificationError):
            download_update(release, "0.3.0", tmp_path, Event())

    assert network.call_count == 2
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "payload",
    [
        b"x" * len(PAYLOAD),
        PAYLOAD[:-1],
        PAYLOAD + b"extra",
    ],
)
def test_invalid_executable_cleanup(tmp_path: Path, release_data, payload):
    release, responses = release_data
    responses[release.executable.url] = payload

    with patch(
        "src.updates.downloader.open_download",
        side_effect=lambda url: BytesIO(responses[url]),
    ):
        with pytest.raises(UpdateVerificationError):
            download_update(release, "0.3.0", tmp_path, Event())

    assert not list(tmp_path.iterdir())


def test_cancel_before_download(tmp_path: Path, release_data):
    release, _ = release_data
    cancel = Event()
    cancel.set()

    with patch("src.updates.downloader.open_download") as network:
        with pytest.raises(DownloadCancelled):
            download_update(release, "0.3.0", tmp_path, cancel)

    network.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_cancel_during_download(tmp_path: Path, release_data):
    release, responses = release_data
    cancel = Event()

    with patch(
        "src.updates.downloader.open_download",
        side_effect=lambda url: BytesIO(responses[url]),
    ):
        with pytest.raises(DownloadCancelled):
            download_update(
                release,
                "0.3.0",
                tmp_path,
                cancel,
                lambda received, total: cancel.set(),
            )

    assert not list(tmp_path.iterdir())


def test_network_failure_cleanup(tmp_path: Path, release_data):
    release, responses = release_data

    def open_response(url):
        if url == release.executable.url:
            raise OSError("Connection interrupted")

        return BytesIO(responses[url])

    with patch(
        "src.updates.downloader.open_download",
        side_effect=open_response,
    ):
        with pytest.raises(OSError):
            download_update(release, "0.3.0", tmp_path, Event())

    assert not list(tmp_path.iterdir())


def test_reject_current_version(tmp_path: Path, release_data):
    release, responses = release_data

    with patch(
        "src.updates.downloader.open_download",
        side_effect=lambda url: BytesIO(responses[url]),
    ) as network:
        with pytest.raises(UpdateVerificationError):
            download_update(release, "0.4.0", tmp_path, Event())

    assert network.call_count == 2
    assert not list(tmp_path.iterdir())
