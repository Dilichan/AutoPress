import logging
from pathlib import Path

from src.updates.executable_wait import wait_for_executable_release
from src.updates.helper_validation import validate_helper
from src.updates.install_recovery import recover_installation
from src.updates.install_replace import replace_prepared_files
from src.updates.mutex import update_mutex
from src.updates.security import UpdateSecurityError
from src.updates.transaction import InstallTransaction

logger = logging.getLogger("autopress.updates")


def execute_helper(transaction_id: str) -> InstallTransaction:
    with update_mutex(timeout_ms=120000) as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle wait timed out")

        transaction = validate_helper(transaction_id)
        executable = Path(transaction.installation.install_path)

        if not wait_for_executable_release(executable, timeout=60):
            raise TimeoutError("Application executable is still in use")

        try:
            return replace_prepared_files(transaction_id)
        except Exception:
            logger.exception("Executable replacement failed")

            try:
                recover_installation(transaction_id)
            except Exception:
                logger.exception("Installation recovery failed")

            raise
