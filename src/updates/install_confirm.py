import msvcrt
from pathlib import Path

from src.updates.file_copy import calculate_digest
from src.updates.install_identity import verify_install_identity
from src.updates.install_replace import verify_digest
from src.updates.install_target import (
    open_install_directory,
    validate_install_binary,
)
from src.updates.mutex import update_mutex
from src.updates.native_fs import open_relative_binary_file
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
)
from src.updates.transaction import (
    InstallTransaction,
    TransactionState,
    transition,
)
from src.updates.transaction_journal import (
    load_transaction,
    save_transaction,
)


def confirm_installation(
    transaction_id: str,
    running_version: str,
    running_path: Path,
) -> InstallTransaction:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            journal = handles["updater"]
            transaction = load_transaction(journal, transaction_id)

            if transaction.state != TransactionState.REPLACED:
                raise UpdateSecurityError("Invalid confirmation state")

            if running_version != transaction.target_version:
                raise UpdateSecurityError("Unexpected running version")

            path = Path(transaction.installation.install_path)

            if running_path != path:
                raise UpdateSecurityError("Unexpected executable path")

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
                ) as installed:
                    validate_install_binary(msvcrt.get_osfhandle(installed.fileno()))
                    verify_digest(
                        calculate_digest(installed),
                        transaction.replacement,
                    )

                transaction = transition(
                    transaction,
                    TransactionState.CONFIRMED,
                )

                save_transaction(
                    journal,
                    transaction,
                    replace=True,
                )

                return transaction
