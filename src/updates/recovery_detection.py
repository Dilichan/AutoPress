from pathlib import Path

from src.updates.install_recovery import RECOVERY_STATES
from src.updates.mutex import update_mutex
from src.updates.recovery import JOURNAL_FILE
from src.updates.security import UpdateSecurityError, open_update_storage
from src.updates.transaction import InstallTransaction
from src.updates.transaction_journal import load_transaction


def find_pending_recovery(
    executable: Path,
) -> InstallTransaction | None:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        pending: list[InstallTransaction] = []

        with open_update_storage() as (root, handles):
            for entry in (root / "updater").iterdir():
                match = JOURNAL_FILE.fullmatch(entry.name)

                if match is None:
                    continue

                transaction = load_transaction(
                    handles["updater"],
                    match.group(1),
                )

                if transaction.state not in RECOVERY_STATES:
                    continue

                if Path(transaction.installation.install_path) != executable:
                    continue

                pending.append(transaction)

        if len(pending) > 1:
            raise UpdateSecurityError("Multiple unfinished installation transactions")

        return pending[0] if pending else None
