from time import monotonic, sleep

from src.updates.mutex import update_mutex
from src.updates.security import open_update_storage
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction


def wait_for_confirmation(
    transaction_id: str,
    timeout: float = 60.0,
) -> bool:
    if not 0 < timeout <= 300:
        raise ValueError("Invalid confirmation timeout")

    deadline = monotonic() + timeout

    while monotonic() < deadline:
        with update_mutex() as acquired:
            if acquired:
                with open_update_storage() as (_, handles):
                    transaction = load_transaction(
                        handles["updater"],
                        transaction_id,
                    )

                    if transaction.state == TransactionState.CONFIRMED:
                        return True

                    if transaction.state != TransactionState.REPLACED:
                        return False

        remaining = deadline - monotonic()

        if remaining <= 0:
            break

        sleep(min(0.25, remaining))

    return False
