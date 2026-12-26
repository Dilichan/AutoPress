import msvcrt
from pathlib import Path
from time import monotonic, sleep

from src.updates.file_copy import FileDigest, calculate_digest
from src.updates.install_files import backup_name, staged_name
from src.updates.install_identity import verify_install_identity
from src.updates.install_target import (
    open_install_directory,
    validate_install_binary,
)
from src.updates.install_verification import verify_transaction_package
from src.updates.mutex import update_mutex
from src.updates.native_fs import (
    open_relative_binary_file,
    rename_relative_file,
)
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
    validate_file_handle,
)
from src.updates.transaction import (
    InstallTransaction,
    TransactionFile,
    TransactionState,
    transition,
)
from src.updates.transaction_journal import (
    load_transaction,
    save_transaction,
)


def verify_digest(
    actual: FileDigest,
    expected: TransactionFile,
) -> None:
    if actual.size != expected.size or actual.sha256 != expected.sha256:
        raise UpdateSecurityError("Executable integrity mismatch")


def replace_prepared_files(
    transaction_id: str,
) -> InstallTransaction:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            journal = handles["updater"]
            transaction = load_transaction(journal, transaction_id)
            verify_transaction_package(transaction, handles["updates"])

            if transaction.state != TransactionState.PREPARED:
                raise UpdateSecurityError("Invalid transaction state")

            path = Path(transaction.installation.install_path)

            with open_install_directory(
                path,
                allow_write_sharing=True,
            ) as parent:
                verify_install_identity(
                    parent,
                    transaction.installation,
                )

                with open_relative_binary_file(
                    handles["backup"],
                    backup_name(transaction_id),
                    existing=True,
                    read_only=True,
                ) as backup:
                    validate_file_handle(msvcrt.get_osfhandle(backup.fileno()))
                    verify_digest(
                        calculate_digest(backup),
                        transaction.original,
                    )

                    with open_relative_binary_file(
                        parent,
                        staged_name(transaction_id),
                        existing=True,
                    ) as staged:
                        handle = msvcrt.get_osfhandle(staged.fileno())
                        validate_install_binary(handle)

                        verify_digest(
                            calculate_digest(staged),
                            transaction.replacement,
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

                        transaction = transition(
                            transaction,
                            TransactionState.REPLACING,
                        )
                        save_transaction(
                            journal,
                            transaction,
                            replace=True,
                        )

                        deadline = monotonic() + 30
                        while True:
                            try:
                                rename_relative_file(handle, parent, "AutoPress.exe", replace=True)
                                break
                            except OSError as error:
                                if error.winerror not in (5, 32, 33) or monotonic() >= deadline:
                                    raise
                                sleep(0.25)

                        verify_digest(
                            calculate_digest(staged),
                            transaction.replacement,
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
                    TransactionState.REPLACED,
                )

                save_transaction(
                    journal,
                    transaction,
                    replace=True,
                )

                return transaction
