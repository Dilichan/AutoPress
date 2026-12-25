import msvcrt
from pathlib import Path

from src.updates.install_files import backup_name, staged_name
from src.updates.install_identity import verify_install_identity
from src.updates.install_target import open_install_directory
from src.updates.mutex import update_mutex
from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
    validate_file_handle,
)
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction

CLEANUP_STATES = frozenset(
    {
        TransactionState.CONFIRMED,
        TransactionState.ROLLED_BACK,
        TransactionState.ABORTED,
    }
)


def remove_protected_file(parent: int, name: str) -> None:
    try:
        with open_relative_binary_file(
            parent,
            name,
            existing=True,
        ) as file:
            handle = msvcrt.get_osfhandle(file.fileno())
            validate_file_handle(handle)
            mark_file_for_deletion(handle)
    except OSError as error:
        if error.winerror != 2:
            raise


def cleanup_installation(transaction_id: str) -> None:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage() as (_, handles):
            transaction = load_transaction(
                handles["updater"],
                transaction_id,
            )

            if transaction.state not in CLEANUP_STATES:
                raise UpdateSecurityError("Installation is not completed")

            path = Path(transaction.installation.install_path)

            with open_install_directory(
                path,
                allow_write_sharing=True,
            ) as parent:
                verify_install_identity(
                    parent,
                    transaction.installation,
                )

                remove_protected_file(
                    parent,
                    staged_name(transaction_id),
                )

            remove_protected_file(
                handles["backup"],
                backup_name(transaction_id),
            )
