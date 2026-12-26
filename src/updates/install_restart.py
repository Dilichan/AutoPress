import msvcrt
import subprocess
from pathlib import Path

from src.updates.file_copy import calculate_digest
from src.updates.install_identity import verify_install_identity
from src.updates.install_replace import verify_digest
from src.updates.install_target import open_install_directory, validate_install_binary
from src.updates.mutex import update_mutex
from src.updates.native_fs import open_relative_binary_file
from src.updates.process_launch import launch_independent
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
)
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction


def restart_installation(transaction_id: str) -> subprocess.Popen[bytes]:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage() as (_, handles):
            transaction = load_transaction(
                handles["updater"],
                transaction_id,
            )

            if transaction.state == TransactionState.REPLACED:
                expected = transaction.replacement
                arguments: tuple[str, ...] = ("--confirm-update", transaction_id)
            elif transaction.state == TransactionState.ROLLED_BACK:
                expected = transaction.original
                arguments = ()
            else:
                raise UpdateSecurityError("Invalid restart transaction state")

            path = Path(transaction.installation.install_path)

            with open_install_directory(path) as parent:
                verify_install_identity(
                    parent,
                    transaction.installation,
                )

                with open_relative_binary_file(
                    parent,
                    "AutoPress.exe",
                    existing=True,
                    read_only=True,
                ) as executable:
                    validate_install_binary(msvcrt.get_osfhandle(executable.fileno()))

                    verify_digest(
                        calculate_digest(executable),
                        expected,
                    )

                    return launch_independent(path, arguments)

