import msvcrt
import os
import subprocess
import sys
from pathlib import Path

from src.updates.file_copy import calculate_digest
from src.updates.install_files import backup_name
from src.updates.install_identity import verify_install_identity
from src.updates.install_recovery import RECOVERY_STATES
from src.updates.install_replace import verify_digest
from src.updates.install_target import open_install_directory, validate_install_handle
from src.updates.mutex import update_mutex
from src.updates.native_fs import open_relative_binary_file
from src.updates.process_launch import launch_independent
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
    validate_file_handle,
)
from src.updates.transaction_journal import load_transaction


def launch_recovery_helper(
    transaction_id: str,
) -> subprocess.Popen[bytes]:
    if not getattr(sys, "frozen", False):
        raise UpdateSecurityError("Packaged application required")

    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage() as (root, handles):
            transaction = load_transaction(
                handles["updater"],
                transaction_id,
            )

            if transaction.state not in RECOVERY_STATES:
                raise UpdateSecurityError("Invalid recovery state")

            path = Path(transaction.installation.install_path)

            if Path(sys.executable) != path:
                raise UpdateSecurityError("Unexpected installation path")

            with open_install_directory(path) as parent:
                verify_install_identity(parent, transaction.installation)

                with open_relative_binary_file(
                    parent,
                    "AutoPress.exe",
                    existing=True,
                    read_only=True,
                ) as installed:
                    validate_install_handle(msvcrt.get_osfhandle(installed.fileno()))
                    actual = calculate_digest(installed)

                    if actual.sha256 != transaction.original.sha256:
                        verify_digest(actual, transaction.replacement)
                    else:
                        verify_digest(actual, transaction.original)

                name = backup_name(transaction_id)

                with open_relative_binary_file(
                    handles["backup"],
                    name,
                    existing=True,
                    read_only=True,
                ) as backup:
                    validate_file_handle(msvcrt.get_osfhandle(backup.fileno()))
                    verify_digest(
                        calculate_digest(backup),
                        transaction.original,
                    )

                    return launch_independent(
                        root / "backup" / name,
                        (
                            "--recover-update",
                            transaction_id,
                            str(os.getpid()),
                        ),
                    )
