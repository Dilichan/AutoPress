import logging
import sys
from pathlib import Path

from src.updates.mutex import helper_mutex
from src.updates.recovery_detection import find_pending_recovery
from src.updates.recovery_request import request_recovery

logger = logging.getLogger("autopress.updates")


def recover_on_startup() -> bool:
    if not getattr(sys, "frozen", False):
        return False

    with helper_mutex(timeout_ms=10000) as acquired:
        if not acquired:
            logger.info("Update helper is already active")
            return True

        transaction = find_pending_recovery(Path(sys.executable))

    if transaction is None:
        return False

    logger.warning(
        "Interrupted update detected: %s (%s)",
        transaction.transaction_id,
        transaction.state.value,
    )

    request_recovery(transaction.transaction_id)

    logger.info("Recovery helper approved; application will exit")
    return True

