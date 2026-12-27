import logging
import msvcrt
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pywintypes
import win32con
import win32file

from src.backends.autostart import remove_installation_tasks
from src.backends.installation_shortcuts import remove_installation_shortcuts
from src.backends.windows_application import unregister_windows_application
from src.updates.executable_wait import wait_for_executable_release
from src.updates.file_copy import FileDigest, calculate_digest
from src.updates.first_install import INITIAL_STAGE, managed_executable
from src.updates.helper_ready import (
    approval_event_id,
    create_ready_event,
    signal_ready,
    wait_for_approval,
    wait_until_ready,
)
from src.updates.install_cleanup import cleanup_installation, remove_protected_file
from src.updates.install_files import prepare_verified_file
from src.updates.install_identity import (
    InstallIdentity,
    capture_install_identity,
    verify_install_identity,
)
from src.updates.install_target import (
    open_install_directory,
    validate_install_binary,
)
from src.updates.mutex import helper_mutex, update_mutex
from src.updates.native_fs import mark_file_for_deletion, open_relative_binary_file
from src.updates.parent_identity import validate_parent_process
from src.updates.process_launch import launch_independent
from src.updates.process_wait import open_process_for_wait, wait_for_process_exit
from src.updates.recovery import JOURNAL_FILE, ensure_no_pending_installations
from src.updates.security import UpdateSecurityError, open_update_storage, validate_file_handle
from src.updates.transaction_journal import journal_name, load_transaction

REMOVAL_HELPER = "--uninstall-helper"
logger = logging.getLogger("autopress.updates")


class RemovalFailed(UpdateSecurityError):
    pass


def helper_name(identifier: str) -> str:
    journal_name(identifier)
    return f"uninstall-{identifier}.exe"


def request_removal() -> subprocess.Popen[bytes]:
    target = managed_executable()
    if not getattr(sys, "frozen", False) or Path(sys.executable) != target:
        raise UpdateSecurityError("Managed installation required")

    identifier = uuid4().hex
    name = helper_name(identifier)
    approval = approval_event_id(identifier)

    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")
        ensure_no_pending_installations()
        with create_ready_event(identifier) as ready, create_ready_event(approval):
            with open_update_storage() as (root, handles):
                with open_install_directory(target) as parent:
                    with open_relative_binary_file(
                        parent, target.name, existing=True, read_only=True,
                    ) as source:
                        validate_install_binary(msvcrt.get_osfhandle(source.fileno()))
                        expected = calculate_digest(source)
                        prepare_verified_file(handles["backup"], name, source, expected)

                try:
                    process = launch_independent(
                        root / "backup" / name, (REMOVAL_HELPER, identifier, str(os.getpid())),
                    )
                except Exception:
                    remove_protected_file(handles["backup"], name)
                    raise

            if not wait_until_ready(ready, timeout_ms=30000) or process.poll() is not None:
                raise UpdateSecurityError("Uninstallation helper did not start")
            signal_ready(approval)
            return process


def capture_removal_target(target: Path, identifier: str) -> tuple[InstallIdentity, FileDigest]:
    name = helper_name(identifier)
    with open_update_storage() as (root, handles):
        if Path(sys.executable) != root / "backup" / name:
            raise UpdateSecurityError("Unexpected uninstallation helper path")
        with open_relative_binary_file(
            handles["backup"], name, existing=True, read_only=True,
        ) as helper:
            validate_file_handle(msvcrt.get_osfhandle(helper.fileno()))
            expected = calculate_digest(helper)

    with open_install_directory(target) as parent:
        identity = capture_install_identity(parent, str(target))
        with open_relative_binary_file(parent, target.name, existing=True, read_only=True) as file:
            validate_install_binary(msvcrt.get_osfhandle(file.fileno()))
            if calculate_digest(file) != expected:
                raise UpdateSecurityError("Uninstallation executable integrity mismatch")

    return identity, expected


def clean_completed_updates(identity: InstallIdentity) -> None:
    with open_update_storage(updater_write_sharing=True) as (root, handles):
        for entry in (root / "updater").iterdir():
            match = JOURNAL_FILE.fullmatch(entry.name)
            if match is None:
                continue
            identifier = match.group(1)
            transaction = load_transaction(handles["updater"], identifier)
            if transaction.installation == identity:
                cleanup_installation(identifier)
                remove_protected_file(handles["updater"], journal_name(identifier))


def remove_managed_installation(
    target: Path, identity: InstallIdentity, expected: FileDigest,
) -> None:
    with update_mutex(timeout_ms=30000) as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")
        ensure_no_pending_installations()
        with open_install_directory(target, allow_write_sharing=True) as parent:
            verify_install_identity(parent, identity)
            if not wait_for_executable_release(target):
                raise UpdateSecurityError("Installed application is still running")
            with open_relative_binary_file(parent, target.name, existing=True) as executable:
                handle = msvcrt.get_osfhandle(executable.fileno())
                validate_install_binary(handle)
                if calculate_digest(executable) != expected:
                    raise UpdateSecurityError("Installed executable changed")

                clean_completed_updates(identity)
                remove_protected_file(parent, INITIAL_STAGE, validate=validate_install_binary)
                remove_installation_tasks(target)
                try:
                    remove_installation_shortcuts(target)
                except Exception:
                    logger.exception("Unable to remove the current user's shortcuts")
                mark_file_for_deletion(handle)
        try:
            unregister_windows_application(target)
        except OSError:
            logger.exception("Unable to remove the AutoPress entry from Windows")

        try:
            target.parent.rmdir()
        except OSError:
            logger.info("Installation directory retained: %s", target.parent)


def run_removal_helper(identifier: str, parent_pid: int) -> None:
    if not getattr(sys, "frozen", False) or not 0 < parent_pid <= 0xFFFFFFFF:
        raise UpdateSecurityError("Invalid uninstallation helper request")

    target = managed_executable()
    with helper_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Another maintenance helper is active")

        with open_process_for_wait(parent_pid) as parent:
            validate_parent_process(parent, target)
            identity, expected = capture_removal_target(target, identifier)
            try:
                if not wait_for_approval(identifier):
                    raise UpdateSecurityError("Uninstallation approval timed out")
                try:
                    if not wait_for_process_exit(parent):
                        raise UpdateSecurityError("Application shutdown timed out")
                    remove_managed_installation(target, identity, expected)
                except Exception as error:
                    raise RemovalFailed("Unable to remove the protected installation") from error
            finally:
                try:
                    # A null destination tells Windows to delete the helper at reboot.
                    win32file.MoveFileEx(
                        sys.executable, None, win32con.MOVEFILE_DELAY_UNTIL_REBOOT,  # type: ignore[arg-type]
                    )
                except (OSError, pywintypes.error):
                    logger.exception("Unable to schedule removal of the private helper copy")
