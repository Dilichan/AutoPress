import logging
from pathlib import Path

from src.updates.executable_wait import wait_for_executable_release
from src.updates.install_recovery import RECOVERY_STATES, recover_installation
from src.updates.install_restart import restart_installation
from src.updates.mutex import helper_mutex, update_mutex
from src.updates.security import UpdateSecurityError, open_update_storage
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction

logger = logging.getLogger("autopress.updates")


def run_recovery_cycle(transaction_id: str) -> int:
    with helper_mutex() as helper_acquired:
        if not helper_acquired:
            raise UpdateSecurityError("Another update helper is active")

        with update_mutex(timeout_ms=30000) as acquired:
            if not acquired:
                raise UpdateSecurityError("Recovery lifecycle is busy")

            with open_update_storage() as (_, handles):
                transaction = load_transaction(
                    handles["updater"],
                    transaction_id,
                )

            if transaction.state not in RECOVERY_STATES:
                raise UpdateSecurityError("Transaction no longer requires recovery")

            path = Path(transaction.installation.install_path)

            if not wait_for_executable_release(path, timeout=60):
                raise TimeoutError("Application executable is still in use")

            transaction = recover_installation(transaction_id)

            if transaction.state != TransactionState.ROLLED_BACK:
                raise UpdateSecurityError("Recovery was not completed")

        restart_installation(transaction_id)

        logger.info("Interrupted update successfully recovered")
        return 0
