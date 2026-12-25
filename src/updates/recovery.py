import logging
import re

from src.updates.lifecycle import discard_update
from src.updates.mutex import update_mutex
from src.updates.security import UpdateSecurityError, open_update_storage
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction

logger = logging.getLogger("autopress.updates")

STAGED_FILE = re.compile(r"(update-[0-9a-f]{32})\.(part|json|sig)")
JOURNAL_FILE = re.compile(r"transaction-([0-9a-f]{32})\.json")

TERMINAL_STATES = frozenset(
    {
        TransactionState.CONFIRMED,
        TransactionState.ABORTED,
        TransactionState.ROLLED_BACK,
    }
)


def recover_updates() -> int:
    removed = 0

    with update_mutex() as acquired:
        if not acquired:
            logger.info("Update recovery skipped: lifecycle is busy")
            return 0

        with open_update_storage() as (root, handles):
            retained: set[str] = set()

            for entry in (root / "updater").iterdir():
                match = JOURNAL_FILE.fullmatch(entry.name)

                if match is None:
                    continue

                transaction = load_transaction(
                    handles["updater"],
                    match.group(1),
                )

                if transaction.state in TERMINAL_STATES:
                    continue

                if transaction.update_name is None:
                    logger.warning("Legacy active transaction; cleanup skipped")
                    return 0

                retained.add(transaction.update_name)

            prefixes: set[str] = set()

            for entry in (root / "updates").iterdir():
                match = STAGED_FILE.fullmatch(entry.name)

                if match is not None:
                    prefixes.add(match.group(1))

            for prefix in sorted(prefixes):
                name = prefix + ".part"

                if name in retained:
                    logger.info("Active update package retained: %s", name)
                    continue

                try:
                    discard_update(name)
                except Exception:
                    logger.exception(
                        "Unable to recover staged update: %s",
                        prefix,
                    )
                else:
                    removed += 1

    logger.info("Update recovery completed: %d groups", removed)

    return removed


def ensure_no_pending_installations() -> None:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage() as (root, handles):
            for entry in (root / "updater").iterdir():
                match = JOURNAL_FILE.fullmatch(entry.name)

                if match is None:
                    continue

                transaction = load_transaction(
                    handles["updater"],
                    match.group(1),
                )

                if transaction.state not in TERMINAL_STATES:
                    raise UpdateSecurityError(
                        f"Unfinished update transaction: "
                        f"{transaction.transaction_id} "
                        f"({transaction.state.value})"
                    )


def recover_prepared_installations() -> int:
    from src.updates.install_abort import abort_prepared_installation

    recovered = 0

    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        pending: list[str] = []

        with open_update_storage() as (root, handles):
            for entry in (root / "updater").iterdir():
                match = JOURNAL_FILE.fullmatch(entry.name)

                if match is None:
                    continue

                transaction = load_transaction(
                    handles["updater"],
                    match.group(1),
                )

                if transaction.state == TransactionState.PREPARED:
                    pending.append(transaction.transaction_id)

        for identifier in pending:
            abort_prepared_installation(identifier)
            recovered += 1
            logger.info("Prepared installation aborted: %s", identifier)

    return recovered


def cleanup_completed_installations() -> int:
    from src.updates.install_cleanup import cleanup_installation

    removed = 0

    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        completed: list[str] = []

        with open_update_storage() as (root, handles):
            for entry in (root / "updater").iterdir():
                match = JOURNAL_FILE.fullmatch(entry.name)

                if match is None:
                    continue

                transaction = load_transaction(
                    handles["updater"],
                    match.group(1),
                )

                if transaction.state in TERMINAL_STATES:
                    completed.append(transaction.transaction_id)

        for identifier in completed:
            try:
                cleanup_installation(identifier)
            except Exception:
                logger.exception(
                    "Installation cleanup deferred: %s",
                    identifier,
                )
            else:
                removed += 1

    return removed
