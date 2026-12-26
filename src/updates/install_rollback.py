import msvcrt
from pathlib import Path

from src.updates.file_copy import FileDigest, calculate_digest
from src.updates.install_files import backup_name, prepare_verified_file
from src.updates.install_identity import verify_install_identity
from src.updates.install_replace import verify_digest
from src.updates.install_target import (
    open_install_directory,
    validate_install_binary,
)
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
    TransactionState,
    transition,
)
from src.updates.transaction_journal import (
    load_transaction,
    save_transaction,
)


def rollback_installation(
    transaction_id: str,
) -> InstallTransaction:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            journal = handles["updater"]
            transaction = load_transaction(journal, transaction_id)

            if transaction.state not in (
                TransactionState.REPLACING,
                TransactionState.REPLACED,
                TransactionState.ROLLING_BACK,
            ):
                raise UpdateSecurityError("Invalid rollback state")

            expected = FileDigest(
                size=transaction.original.size,
                sha256=transaction.original.sha256,
            )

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
                        "AutoPress.exe",
                        existing=True,
                        read_only=True,
                    ) as installed:
                        validate_install_binary(msvcrt.get_osfhandle(installed.fileno()))
                        actual = calculate_digest(installed)

                    if actual != expected:
                        verify_digest(
                            actual,
                            transaction.replacement,
                        )

                    if transaction.state != TransactionState.ROLLING_BACK:
                        transaction = transition(
                            transaction,
                            TransactionState.ROLLING_BACK,
                        )
                        save_transaction(
                            journal,
                            transaction,
                            replace=True,
                        )

                    if actual != expected:
                        from uuid import uuid4

                        temporary = f"rollback-{uuid4().hex}.tmp"

                        prepare_verified_file(
                            parent,
                            temporary,
                            backup,
                            expected,
                            validate=validate_install_binary,
                        )

                        with open_relative_binary_file(
                            parent,
                            temporary,
                            existing=True,
                        ) as restored:
                            handle = msvcrt.get_osfhandle(restored.fileno())
                            validate_install_binary(handle)
                            verify_digest(
                                calculate_digest(restored),
                                transaction.original,
                            )

                            rename_relative_file(
                                handle,
                                parent,
                                "AutoPress.exe",
                                replace=True,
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
                            transaction.original,
                        )

                    transaction = transition(
                        transaction,
                        TransactionState.ROLLED_BACK,
                    )

                    save_transaction(
                        journal,
                        transaction,
                        replace=True,
                    )

                    return transaction
