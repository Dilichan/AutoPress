import logging
import re

from src.updates.lifecycle import discard_update
from src.updates.mutex import update_mutex
from src.updates.security import open_update_storage

logger = logging.getLogger("autopress.updates")

STAGED_FILE = re.compile(r"(update-[0-9a-f]{32})\.(part|json|sig)")


def recover_updates() -> int:
    removed = 0

    with update_mutex() as acquired:
        if not acquired:
            logger.info("Update recovery skipped: lifecycle is busy")
            return 0

        with open_update_storage() as (root, _):
            prefixes: set[str] = set()

            for entry in (root / "updates").iterdir():
                match = STAGED_FILE.fullmatch(entry.name)

                if match is not None:
                    prefixes.add(match.group(1))

            for prefix in sorted(prefixes):
                try:
                    discard_update(prefix + ".part")
                except Exception:
                    logger.exception(
                        "Unable to recover staged update: %s",
                        prefix,
                    )
                else:
                    removed += 1

    logger.info("Update recovery completed: %d groups", removed)

    return removed
