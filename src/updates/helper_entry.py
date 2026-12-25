import logging
from pathlib import Path

from src.core.runtime import application_root, configure_logging
from src.updates.helper_ready import wait_for_approval
from src.updates.helper_validation import validate_helper
from src.updates.mutex import helper_mutex
from src.updates.parent_identity import validate_parent_process
from src.updates.process_wait import open_process_for_wait, wait_for_process_exit
from src.updates.recovery_cycle import run_recovery_cycle
from src.updates.security import UpdateSecurityError
from src.updates.transaction_journal import journal_name
from src.updates.update_cycle import run_update_cycle

logger = logging.getLogger("autopress.updates")


def dispatch_update_helper(arguments: list[str]) -> int | None:
    modes = {"--update-helper", "--recover-update"}

    if not modes.intersection(arguments):
        return None

    try:
        configure_logging(application_root())

        if len(arguments) != 3 or arguments[0] not in modes:
            raise UpdateSecurityError("Invalid update helper arguments")

        recovery = arguments[0] == "--recover-update"
        transaction_id = arguments[1]
        journal_name(transaction_id)

        parent_pid = int(arguments[2])

        if not 0 < parent_pid <= 0xFFFFFFFF:
            raise ValueError("Invalid parent process identifier")

        with helper_mutex() as acquired:
            if not acquired:
                raise UpdateSecurityError("Another update helper is active")

            logger.info("Independent helper started; recovery=%s", recovery)

            transaction = validate_helper(
                transaction_id,
                recovery=recovery,
            )

            with open_process_for_wait(parent_pid) as parent_handle:
                validate_parent_process(
                    parent_handle,
                    Path(transaction.installation.install_path),
                )

                if not wait_for_approval(transaction_id):
                    raise TimeoutError("Update approval timed out")

                if not wait_for_process_exit(parent_handle, timeout_ms=60000):
                    raise TimeoutError("Application shutdown timed out")

            if recovery:
                return run_recovery_cycle(transaction_id)

            return run_update_cycle(transaction_id)

    except Exception:
        logger.exception("Update helper execution failed")
        return 2
