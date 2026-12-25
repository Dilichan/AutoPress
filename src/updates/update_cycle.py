import logging
from pathlib import Path

from src.updates.confirmation_wait import wait_for_confirmation
from src.updates.executable_wait import wait_for_executable_release
from src.updates.helper_executor import execute_helper
from src.updates.install_recovery import recover_installation
from src.updates.install_restart import restart_installation
from src.updates.mutex import update_mutex
from src.updates.security import UpdateSecurityError, open_update_storage
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction

logger = logging.getLogger("autopress.updates")


def run_update_cycle(transaction_id: str) -> int:
    transaction = execute_helper(transaction_id)
    path = Path(transaction.installation.install_path)

    try:
        process = restart_installation(transaction_id)

        if wait_for_confirmation(transaction_id):
            logger.info("Update successfully confirmed")
            return 0

        if process.poll() is None:
            logger.error("Unconfirmed application is still running")
            return 2

    except Exception:
        logger.exception("Updated application startup failed")

    with update_mutex(timeout_ms=30000) as acquired:
        if not acquired:
            raise UpdateSecurityError("Recovery lifecycle is busy")

        with open_update_storage() as (_, handles):
            transaction = load_transaction(
                handles["updater"],
                transaction_id,
            )

        if transaction.state == TransactionState.CONFIRMED:
            return 0

        if not wait_for_executable_release(path, timeout=60):
            logger.error("Recovery deferred: executable is in use")
            return 2

        transaction = recover_installation(transaction_id)

        if transaction.state != TransactionState.ROLLED_BACK:
            raise UpdateSecurityError("Rollback was not completed")

        restart_installation(transaction_id)

    logger.warning("Previous application version restored")
    return 1
