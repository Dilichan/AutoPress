import msvcrt
import sys
from pathlib import Path

from src.updates.file_copy import calculate_digest
from src.updates.install_files import backup_name
from src.updates.install_recovery import RECOVERY_STATES
from src.updates.install_replace import verify_digest
from src.updates.install_verification import verify_transaction_package
from src.updates.native_fs import open_relative_binary_file
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
    require_elevation,
    validate_file_handle,
)
from src.updates.transaction import InstallTransaction, TransactionState
from src.updates.transaction_journal import load_transaction
from src.version import APP_VERSION


def validate_helper(transaction_id: str, *, recovery: bool = False) -> InstallTransaction:
    require_elevation()

    if not getattr(sys, "frozen", False):
        raise UpdateSecurityError("Packaged updater required")

    with open_update_storage() as (root, handles):
        transaction = load_transaction(
            handles["updater"],
            transaction_id,
        )

        allowed = RECOVERY_STATES if recovery else {TransactionState.PREPARED}
        if transaction.state not in allowed:
            raise UpdateSecurityError("Invalid helper transaction state")

        if APP_VERSION != transaction.current_version:
            raise UpdateSecurityError("Unexpected helper version")

        name = backup_name(transaction_id)
        expected_path = root / "backup" / name

        if Path(sys.executable) != expected_path:
            raise UpdateSecurityError("Unexpected helper executable path")

        with open_relative_binary_file(
            handles["backup"],
            name,
            existing=True,
            read_only=True,
        ) as executable:
            validate_file_handle(msvcrt.get_osfhandle(executable.fileno()))

            verify_digest(
                calculate_digest(executable),
                transaction.original,
            )

        if not recovery:
            verify_transaction_package(
                transaction,
                handles["updates"],
            )

        return transaction
