import msvcrt
from pathlib import Path

from src.updates.file_copy import calculate_digest
from src.updates.install_identity import verify_install_identity
from src.updates.install_replace import verify_digest
from src.updates.install_target import (
    open_install_directory,
    validate_install_handle,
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


def abort_prepared_installation(
    transaction_id: str,
) -> InstallTransaction:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            journal = handles["updater"]
            transaction = load_transaction(journal, transaction_id)

            if transaction.state == TransactionState.ABORTED:
                return transaction

            if transaction.state != TransactionState.PREPARED:
                raise UpdateSecurityError("Invalid installation abort state")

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
                ) as installed:
                    validate_install_handle(msvcrt.get_osfhandle(installed.fileno()))
                    verify_digest(
                        calculate_digest(installed),
                        transaction.original,
                    )

                transaction = transition(
                    transaction,
                    TransactionState.ABORTED,
                )

                save_transaction(
                    journal,
                    transaction,
                    replace=True,
                )

                return transaction
