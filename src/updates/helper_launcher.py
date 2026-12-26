import msvcrt
import os
import subprocess
import sys
from pathlib import Path

from src.updates.file_copy import calculate_digest
from src.updates.install_files import backup_name
from src.updates.install_identity import verify_install_identity
from src.updates.install_replace import verify_digest
from src.updates.install_target import open_install_directory, validate_install_binary
from src.updates.install_verification import verify_transaction_package
from src.updates.mutex import update_mutex
from src.updates.native_fs import open_relative_binary_file
from src.updates.process_launch import launch_independent
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
    validate_file_handle,
)
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction


def launch_update_helper(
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

            if transaction.state != TransactionState.PREPARED:
                raise UpdateSecurityError("Invalid transaction state")

            running_path = Path(sys.executable)
            install_path = Path(transaction.installation.install_path)

            if running_path != install_path:
                raise UpdateSecurityError("Installation does not match running application")

            verify_transaction_package(
                transaction,
                handles["updates"],
            )

            with open_install_directory(install_path) as parent:
                verify_install_identity(
                    parent,
                    transaction.installation,
                )

                with open_relative_binary_file(
                    parent,
                    "AutoPress.exe",
                    existing=True,
                    read_only=True,
                ) as original:
                    validate_install_binary(msvcrt.get_osfhandle(original.fileno()))
                    verify_digest(
                        calculate_digest(original),
                        transaction.original,
                    )

                name = backup_name(transaction_id)

                with open_relative_binary_file(
                    handles["backup"],
                    name,
                    existing=True,
                    read_only=True,
                ) as helper:
                    validate_file_handle(msvcrt.get_osfhandle(helper.fileno()))

                    verify_digest(
                        calculate_digest(helper),
                        transaction.original,
                    )

                    return launch_independent(
                        root / "backup" / name,
                        (
                            "--update-helper",
                            transaction_id,
                            str(os.getpid()),
                        ),
                    )
