import msvcrt
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import cast
from uuid import uuid4

import win32api

from src.updates.downloader import check_cancel, download_bytes
from src.updates.file_copy import FileDigest, calculate_digest
from src.updates.github_client import GitHubClient
from src.updates.helper_ready import create_ready_event, wait_until_ready
from src.updates.install_cleanup import remove_protected_file
from src.updates.install_files import prepare_verified_file
from src.updates.install_target import (
    open_install_executable,
    open_protected_directory,
    validate_install_binary,
)
from src.updates.installation_options import InstallationOptions
from src.updates.manifest import UpdateManifest
from src.updates.mutex import update_mutex
from src.updates.native_fs import (
    close_native_handle,
    open_relative_binary_file,
    rename_relative_file,
)
from src.updates.process_launch import launch_independent
from src.updates.security import UpdateSecurityError, ensure_relative_directory
from src.updates.verification import MAX_MANIFEST_SIZE, SIGNATURE_SIZE, verify_release_manifest
from src.version import APP_VERSION

INITIAL_STAGE = "initial-install.tmp"
INSTALLED_LAUNCH = "--installed-launch"


def managed_executable() -> Path:
    from win32com.shell import shell

    folder = Path(shell.SHGetKnownFolderPath(shell.FOLDERID_ProgramFilesX64, 0, None))
    return folder / "AutoPress" / "AutoPress.exe"


@contextmanager
def open_managed_directory(executable: Path) -> Iterator[int]:
    with open_protected_directory(executable.parent.parent) as program_files:
        parent = ensure_relative_directory(
            program_files,
            executable.parent.name,
            allow_write_sharing=True,
            allow_users_execute=True,
        )
        try:
            yield parent
        finally:
            close_native_handle(parent)


def download_installation_manifest(version: str, cancel: Event) -> UpdateManifest:
    release = GitHubClient().get_installation_release(version)
    data = download_bytes(release.manifest.url, release.manifest.size, MAX_MANIFEST_SIZE, cancel)
    signature = download_bytes(
        release.signature.url, release.signature.size, SIGNATURE_SIZE, cancel,
    )
    return verify_release_manifest(data, signature, version)


def read_installation_manifest(executable: Path, cancel: Event) -> UpdateManifest:
    try:
        with (executable.parent / "update.json").open("rb") as manifest_file:
            data = manifest_file.read(MAX_MANIFEST_SIZE + 1)
        with (executable.parent / "update.sig").open("rb") as signature_file:
            signature = signature_file.read(SIGNATURE_SIZE + 1)
    except FileNotFoundError:
        return download_installation_manifest(APP_VERSION, cancel)

    return verify_release_manifest(data, signature, APP_VERSION)


def verify_existing_installation(parent: int, target: Path, cancel: Event) -> None:
    with open_relative_binary_file(parent, target.name, existing=True, read_only=True) as file:
        validate_install_binary(msvcrt.get_osfhandle(file.fileno()))
        version = cast(str, win32api.GetFileVersionInfo(
            str(target), r"\StringFileInfo\040904B0\ProductVersion",
        ))
        manifest = download_installation_manifest(version, cancel)
        if calculate_digest(file) != FileDigest(manifest.size, manifest.sha256):
            raise UpdateSecurityError("Installed executable differs from its signed release")


def publish_initial_installation(
    parent: int, executable: Path, source: Path, expected: FileDigest, cancel: Event,
) -> None:
    remove_protected_file(parent, INITIAL_STAGE, validate=validate_install_binary)
    try:
        with open_relative_binary_file(
            parent, executable.name, existing=True, read_only=True,
        ) as file:
            validate_install_binary(msvcrt.get_osfhandle(file.fileno()))
            if calculate_digest(file) != expected:
                raise UpdateSecurityError("A different executable is already installed")
            return
    except OSError as error:
        if error.winerror != 2:
            raise

    check_cancel(cancel, float("inf"))
    try:
        with source.open("rb") as file:
            prepare_verified_file(
                parent, INITIAL_STAGE, file, expected, validate=validate_install_binary,
            )
        check_cancel(cancel, float("inf"))
        with open_relative_binary_file(parent, INITIAL_STAGE, existing=True) as staging:
            handle = msvcrt.get_osfhandle(staging.fileno())
            validate_install_binary(handle)
            if calculate_digest(staging) != expected:
                raise UpdateSecurityError("Staged executable integrity mismatch")
            rename_relative_file(handle, parent, executable.name)
    finally:
        remove_protected_file(parent, INITIAL_STAGE, validate=validate_install_binary)


def install_and_launch(
    cancel: Event, options: InstallationOptions = InstallationOptions.NONE,
) -> subprocess.Popen[bytes]:
    if not getattr(sys, "frozen", False):
        raise UpdateSecurityError("Packaged application required")

    check_cancel(cancel, float("inf"))
    source = Path(sys.executable)
    target = managed_executable()
    existing = target.is_file()
    manifest = None if existing else read_installation_manifest(source, cancel)

    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")
        with open_managed_directory(target) as parent:
            if manifest is not None:
                expected = FileDigest(manifest.size, manifest.sha256)
                publish_initial_installation(parent, target, source, expected, cancel)
            check_cancel(cancel, float("inf"))
            with open_install_executable(parent) as handle:
                validate_install_binary(handle)
                if existing:
                    verify_existing_installation(parent, target, cancel)
                check_cancel(cancel, float("inf"))
                identifier = uuid4().hex
                with create_ready_event(identifier) as ready:
                    arguments: tuple[str, ...] = (INSTALLED_LAUNCH, identifier)
                    if manifest is not None and options:
                        arguments += (str(int(options)),)
                    process = launch_independent(target, arguments)
                    if not wait_until_ready(ready, timeout_ms=30000) or process.poll() is not None:
                        raise UpdateSecurityError("Installed application did not start")
                    return process
