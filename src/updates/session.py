import logging
from contextlib import ExitStack

from src.updates.mutex import update_mutex
from src.updates.recovery import (
    cleanup_completed_installations,
    ensure_no_pending_installations,
    recover_prepared_installations,
    recover_updates,
)

logger = logging.getLogger("autopress.updates")


class UpdateSession:
    def __init__(self) -> None:
        self._stack = ExitStack()
        self.active = False

    def start(self) -> bool:
        if self.active:
            return True

        try:
            acquired = self._stack.enter_context(update_mutex())

            if not acquired:
                self._stack.close()
                logger.warning("Update lifecycle is busy")
                return False

            recover_prepared_installations()
            recover_updates()
            ensure_no_pending_installations()
            cleanup_completed_installations()

            self.active = True
            logger.info("Update lifecycle acquired")
            return True

        except Exception:
            self._stack.close()
            logger.exception("Unable to initialize update lifecycle")
            return False

    def close(self) -> None:
        self._stack.close()
        self.active = False
