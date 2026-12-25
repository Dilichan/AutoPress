import sys
from pathlib import Path

from src.updates.install_confirm import confirm_installation
from src.updates.mutex import update_mutex
from src.updates.security import UpdateSecurityError
from src.updates.transaction_journal import journal_name
from src.version import APP_VERSION


def confirmation_transaction(arguments: list[str]) -> str | None:
    if "--confirm-update" not in arguments:
        return None

    if len(arguments) != 2 or arguments[0] != "--confirm-update":
        raise ValueError("Invalid update confirmation arguments")

    transaction_id = arguments[1]
    journal_name(transaction_id)

    return transaction_id


def confirm_running_update(transaction_id: str) -> None:
    if not getattr(sys, "frozen", False):
        raise UpdateSecurityError("Packaged application required")

    with update_mutex(timeout_ms=30000) as acquired:
        if not acquired:
            raise UpdateSecurityError("Update confirmation timed out")

        confirm_installation(
            transaction_id,
            APP_VERSION,
            Path(sys.executable),
        )
