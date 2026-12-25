import logging
from pathlib import Path

from src.core.runtime import application_root, configure_logging
from src.updates.helper_ready import wait_for_approval
from src.updates.helper_validation import validate_helper
from src.updates.parent_identity import validate_parent_process
from src.updates.process_wait import open_process_for_wait, wait_for_process_exit
from src.updates.security import UpdateSecurityError
from src.updates.transaction_journal import journal_name
from src.updates.update_cycle import run_update_cycle

logger = logging.getLogger("autopress.updates")


def dispatch_update_helper(arguments: list[str]) -> int | None:
    if "--update-helper" not in arguments:
        return None

    try:
        configure_logging(application_root())
        logger.info("Independent update helper started")

        if len(arguments) != 3 or arguments[0] != "--update-helper":
            raise UpdateSecurityError("Invalid update helper arguments")

        transaction_id = arguments[1]
        journal_name(transaction_id)

        parent_pid = int(arguments[2])

        if not 0 < parent_pid <= 0xFFFFFFFF:
            raise ValueError("Invalid parent process identifier")

        transaction = validate_helper(transaction_id)
        with open_process_for_wait(parent_pid) as parent_handle:
            validate_parent_process(parent_handle, Path(transaction.installation.install_path))
            if not wait_for_approval(transaction_id):
                raise TimeoutError("Update approval timed out")
            if not wait_for_process_exit(parent_handle, timeout_ms=60000):
                raise TimeoutError("Application shutdown timed out")
        return run_update_cycle(transaction_id)

    except Exception:
        logger.exception("Update helper execution failed")
        return 2
