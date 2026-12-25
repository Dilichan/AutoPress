import logging
import msvcrt
from typing import BinaryIO

from src.updates.file_copy import FileDigest, copy_verified
from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)
from src.updates.security import validate_file_handle
from src.updates.transaction_journal import journal_name

logger = logging.getLogger("autopress.updates")


def backup_name(transaction_id: str) -> str:
    journal_name(transaction_id)
    return f"backup-{transaction_id}.exe"


def staged_name(transaction_id: str) -> str:
    journal_name(transaction_id)
    return f"staged-{transaction_id}.tmp"


def prepare_verified_file(
    parent: int,
    name: str,
    source: BinaryIO,
    expected: FileDigest,
) -> FileDigest:
    with open_relative_binary_file(parent, name) as destination:
        handle = msvcrt.get_osfhandle(destination.fileno())
        completed = False

        try:
            validate_file_handle(handle)

            actual = copy_verified(
                source,
                destination,
                expected,
            )

            validate_file_handle(handle)

            completed = True
            return actual

        finally:
            if not completed:
                try:
                    mark_file_for_deletion(handle)
                except OSError:
                    logger.exception("Unable to remove incomplete installation file")
