import msvcrt
from pathlib import Path
from uuid import uuid4

import win32file

from src.updates.file_copy import FileDigest, calculate_digest
from src.updates.install_files import (
    backup_name,
    prepare_verified_file,
    staged_name,
)
from src.updates.install_identity import (
    capture_install_identity,
    verify_install_identity,
)
from src.updates.install_target import (
    open_install_directory,
    validate_install_binary,
)
from src.updates.lifecycle import open_verified_update
from src.updates.mutex import update_mutex
from src.updates.native_fs import open_relative_binary_file
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
)
from src.updates.transaction import (
    InstallTransaction,
    TransactionFile,
    TransactionState,
)
from src.updates.transaction_journal import save_transaction


def prepare_installation(
    install_path: Path,
    update_name: str,
    current_version: str,
    target_version: str,
) -> InstallTransaction:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            with open_verified_update(
                update_name,
                target_version,
                current_version,
                parent_handle=handles["updates"],
            ) as (replacement, manifest):
                expected = FileDigest(
                    size=manifest.size,
                    sha256=manifest.sha256,
                )

                with open_install_directory(
                    install_path,
                    allow_write_sharing=True,
                ) as parent:
                    identity = capture_install_identity(
                        parent,
                        str(install_path),
                    )

                    with open_relative_binary_file(
                        parent,
                        "AutoPress.exe",
                        existing=True,
                        read_only=True,
                    ) as original:
                        handle = msvcrt.get_osfhandle(original.fileno())
                        validate_install_binary(handle)

                        information = win32file.GetFileInformationByHandle(handle)

                        if information[7] != 1:
                            raise UpdateSecurityError("Unexpected executable hard links")

                        original_digest = calculate_digest(original)

                        transaction = InstallTransaction(
                            schema_version=3,
                            update_name=update_name,
                            transaction_id=uuid4().hex,
                            state=TransactionState.PREPARED,
                            current_version=current_version,
                            target_version=target_version,
                            installation=identity,
                            original=TransactionFile(
                                size=original_digest.size,
                                sha256=original_digest.sha256,
                            ),
                            replacement=TransactionFile(
                                size=expected.size,
                                sha256=expected.sha256,
                            ),
                        )

                        prepare_verified_file(
                            handles["backup"],
                            backup_name(transaction.transaction_id),
                            original,
                            original_digest,
                        )

                        prepare_verified_file(
                            parent,
                            staged_name(transaction.transaction_id),
                            replacement,
                            expected,
                            validate=validate_install_binary,
                        )

                        verify_install_identity(parent, identity)

                        save_transaction(
                            handles["updater"],
                            transaction,
                        )

                        return transaction
