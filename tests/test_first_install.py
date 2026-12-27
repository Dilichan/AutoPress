import ctypes
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from threading import Event
from typing import BinaryIO
from unittest.mock import Mock
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.updates import first_install, verification
from src.updates.downloader import DownloadCancelled
from src.updates.file_copy import FileDigest
from src.updates.install_target import open_install_target, validate_install_binary
from src.updates.manifest import UpdateManifest
from src.updates.security import UpdateSecurityError, is_elevated
from src.version import APP_VERSION


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    installed = tmp_path / "installed"
    installed.mkdir()
    rename_to: Path | None = None

    @contextmanager
    def open_file(
        parent: int, name: str, *, existing: bool = False, read_only: bool = False,
    ) -> Iterator[BinaryIO]:
        nonlocal rename_to
        path = installed / name
        if existing and not path.exists():
            raise ctypes.WinError(2)
        with path.open("rb" if read_only else "r+b" if existing else "x+b") as file:
            yield file
        if rename_to is not None:
            path.rename(rename_to)
            rename_to = None

    def rename(handle: int, parent: int, name: str) -> None:
        nonlocal rename_to
        rename_to = installed / name

    def remove(parent: int, name: str, *, validate: object) -> None:
        (installed / name).unlink(missing_ok=True)

    monkeypatch.setattr(first_install, "open_relative_binary_file", open_file)
    monkeypatch.setattr("src.updates.install_files.open_relative_binary_file", open_file)
    monkeypatch.setattr(first_install, "rename_relative_file", rename)
    monkeypatch.setattr(first_install, "remove_protected_file", remove)
    monkeypatch.setattr(first_install, "validate_install_binary", Mock())
    monkeypatch.setattr("src.updates.install_files.mark_file_for_deletion", Mock())
    return installed / "AutoPress.exe"


def test_offline_signed_manifest_and_tampering(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    trusted = Ed25519PrivateKey.generate()
    monkeypatch.setattr(
        verification, "PUBLIC_KEY_HEX", trusted.public_key().public_bytes_raw().hex(),
    )
    monkeypatch.setattr(first_install, "GitHubClient", Mock(side_effect=AssertionError("network")))
    manifest = UpdateManifest(
        version=APP_VERSION, size=3, sha256=hashlib.sha256(b"exe").hexdigest(),
    )
    data = manifest.model_dump_json().encode()
    (tmp_path / "update.json").write_bytes(data)
    signature_path = tmp_path / "update.sig"
    signature_path.write_bytes(trusted.sign(data))
    source = tmp_path / "AutoPress.exe"
    assert first_install.read_installation_manifest(source, Event()) == manifest

    signature_path.write_bytes(b"x" * 64)
    with pytest.raises(verification.UpdateVerificationError):
        first_install.read_installation_manifest(source, Event())


def test_offline_without_sidecars_does_not_begin_installation(tmp_path: Path, monkeypatch):
    open_directory = Mock()
    client = Mock()
    client.get_installation_release.side_effect = OSError("offline")
    monkeypatch.setattr(first_install.sys, "frozen", True, raising=False)
    monkeypatch.setattr(first_install.sys, "executable", str(tmp_path / "AutoPress.exe"))
    monkeypatch.setattr(first_install, "managed_executable", lambda: tmp_path / "installed.exe")
    monkeypatch.setattr(first_install, "GitHubClient", lambda: client)
    monkeypatch.setattr(first_install, "open_managed_directory", open_directory)
    with pytest.raises(OSError, match="offline"):
        first_install.install_and_launch(Event())
    client.get_installation_release.assert_called_once_with(APP_VERSION)
    open_directory.assert_not_called()


def test_existing_installation_is_checked_against_its_own_release(target: Path, monkeypatch):
    target.write_bytes(b"installed")
    manifest = UpdateManifest(
        version="0.5.1", size=9, sha256=hashlib.sha256(b"installed").hexdigest(),
    )
    monkeypatch.setattr(first_install.win32api, "GetFileVersionInfo", lambda *_: "0.5.1")
    fetch = Mock(return_value=manifest)
    monkeypatch.setattr(first_install, "download_installation_manifest", fetch)
    cancel = Event()

    first_install.verify_existing_installation(1, target, cancel)
    fetch.assert_called_once_with("0.5.1", cancel)

    target.write_bytes(b"tampered")
    with pytest.raises(UpdateSecurityError, match="differs"):
        first_install.verify_existing_installation(1, target, cancel)


def test_install_button_hands_off_to_existing_installation(target: Path, monkeypatch):
    target.write_bytes(b"installed")
    monkeypatch.setattr(first_install.sys, "frozen", True, raising=False)
    monkeypatch.setattr(first_install, "managed_executable", lambda: target)
    monkeypatch.setattr(first_install, "update_mutex", lambda: nullcontext(True))
    monkeypatch.setattr(first_install, "open_managed_directory", lambda _: nullcontext(1))
    monkeypatch.setattr(first_install, "open_install_executable", lambda _: nullcontext(2))
    verify = Mock()
    publish = Mock()
    process = Mock()
    process.poll.return_value = None
    launch = Mock(return_value=process)
    monkeypatch.setattr(first_install, "verify_existing_installation", verify)
    monkeypatch.setattr(first_install, "publish_initial_installation", publish)
    monkeypatch.setattr(first_install, "launch_independent", launch)
    monkeypatch.setattr(first_install, "create_ready_event", lambda _: nullcontext(3))
    monkeypatch.setattr(first_install, "wait_until_ready", Mock(return_value=True))

    cancel = Event()
    assert first_install.install_and_launch(cancel) is process
    verify.assert_called_once_with(1, target, cancel)
    publish.assert_not_called()
    assert launch.call_args.args[0] == target
    assert launch.call_args.args[1][0] == first_install.INSTALLED_LAUNCH


def test_publish_retries_and_never_replaces_different_installation(target: Path, tmp_path: Path):
    source = tmp_path / "AutoPress.exe"
    source.write_bytes(b"approved")
    expected = FileDigest(8, hashlib.sha256(b"approved").hexdigest())
    staging = target.with_name(first_install.INITIAL_STAGE)
    staging.write_bytes(b"interrupted")

    first_install.publish_initial_installation(1, target, source, expected, Event())
    first_install.publish_initial_installation(1, target, source, expected, Event())
    assert target.read_bytes() == b"approved"
    assert not staging.exists()

    target.write_bytes(b"existing")
    with pytest.raises(UpdateSecurityError, match="already installed"):
        first_install.publish_initial_installation(1, target, source, expected, Event())
    assert target.read_bytes() == b"existing"


def test_cancelled_or_modified_copy_can_be_retried(target: Path, tmp_path: Path):
    source = tmp_path / "AutoPress.exe"
    source.write_bytes(b"modified")
    expected = FileDigest(8, hashlib.sha256(b"approved").hexdigest())
    cancel = Event()
    cancel.set()
    with pytest.raises(DownloadCancelled):
        first_install.publish_initial_installation(1, target, source, expected, cancel)
    cancel.clear()
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        first_install.publish_initial_installation(1, target, source, expected, cancel)
    assert not target.exists()
    assert not target.with_name(first_install.INITIAL_STAGE).exists()

    source.write_bytes(b"approved")
    first_install.publish_initial_installation(1, target, source, expected, cancel)
    assert target.read_bytes() == b"approved"


@pytest.mark.skipif(not is_elevated(), reason="requires elevated Program Files access")
def test_native_installation_and_acl_in_program_files(tmp_path: Path):
    source = tmp_path / "AutoPress.exe"
    source.write_bytes(b"test fixture")
    expected = FileDigest(12, hashlib.sha256(b"test fixture").hexdigest())
    program_files = first_install.managed_executable().parent.parent
    directory = program_files / f"AutoPress-test-{uuid4().hex}"
    target = directory / "AutoPress.exe"
    try:
        with first_install.open_managed_directory(target) as parent:
            first_install.publish_initial_installation(parent, target, source, expected, Event())
        with open_install_target(target) as (_, handle):
            validate_install_binary(handle)
        assert target.read_bytes() == source.read_bytes()
    finally:
        target.unlink(missing_ok=True)
        if directory.exists():
            directory.rmdir()
