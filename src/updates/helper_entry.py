import logging

from src.updates.helper_ready import wait_for_approval
from src.updates.helper_validation import validate_helper
from src.updates.security import UpdateSecurityError
from src.updates.transaction_journal import journal_name
from src.updates.update_cycle import run_update_cycle

logger = logging.getLogger("autopress.updates")


def dispatch_update_helper(arguments: list[str]) -> int | None:
    if "--update-helper" not in arguments:
        return None

    try:
        if len(arguments) != 3 or arguments[0] != "--update-helper":
            raise UpdateSecurityError("Invalid update helper arguments")

        transaction_id = arguments[1]
        journal_name(transaction_id)

        parent_pid = int(arguments[2])

        if not 0 < parent_pid <= 0xFFFFFFFF:
            raise ValueError("Invalid parent process identifier")

        validate_helper(transaction_id)
        if not wait_for_approval(transaction_id):
            raise TimeoutError("Update approval timed out")
        return run_update_cycle(transaction_id)

    except Exception:
        logger.exception("Update helper execution failed")
        return 2
