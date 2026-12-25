import logging
import msvcrt
import os
import re
from uuid import uuid4

from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
    rename_relative_file,
)
from src.updates.security import (
    UpdateSecurityError,
    validate_file_handle,
)
from src.updates.transaction import InstallTransaction

logger = logging.getLogger("autopress.updates")

MAX_JOURNAL_SIZE = 64 * 1024
TRANSACTION_ID = re.compile(r"[0-9a-f]{32}")


def journal_name(transaction_id: str) -> str:
    if not TRANSACTION_ID.fullmatch(transaction_id):
        raise UpdateSecurityError("Invalid transaction identifier")

    return f"transaction-{transaction_id}.json"


def save_transaction(
    parent: int,
    transaction: InstallTransaction,
    *,
    replace: bool = False,
) -> None:
    name = journal_name(transaction.transaction_id)
    data = transaction.model_dump_json().encode("utf-8")

    if not 0 < len(data) <= MAX_JOURNAL_SIZE:
        raise UpdateSecurityError("Invalid journal size")

    temporary = f"journal-{uuid4().hex}.tmp"

    with open_relative_binary_file(parent, temporary) as file:
        handle = msvcrt.get_osfhandle(file.fileno())
        committed = False

        try:
            validate_file_handle(handle)

            if file.write(data) != len(data):
                raise OSError("Incomplete journal write")

            file.flush()
            os.fsync(file.fileno())

            file.seek(0)

            if file.read(MAX_JOURNAL_SIZE + 1) != data:
                raise UpdateSecurityError("Journal integrity mismatch")

            validate_file_handle(handle)

            rename_relative_file(
                handle,
                parent,
                name,
                replace=replace,
            )

            committed = True

        finally:
            if not committed:
                try:
                    mark_file_for_deletion(handle)
                except OSError:
                    logger.exception("Unable to remove temporary journal")


def load_transaction(
    parent: int,
    transaction_id: str,
) -> InstallTransaction:
    name = journal_name(transaction_id)

    with open_relative_binary_file(
        parent,
        name,
        existing=True,
    ) as file:
        validate_file_handle(msvcrt.get_osfhandle(file.fileno()))

        data = file.read(MAX_JOURNAL_SIZE + 1)

        if not 0 < len(data) <= MAX_JOURNAL_SIZE:
            raise UpdateSecurityError("Invalid journal size")

        transaction = InstallTransaction.model_validate_json(data)

        if transaction.transaction_id != transaction_id:
            raise UpdateSecurityError("Journal identifier mismatch")

        return transaction
