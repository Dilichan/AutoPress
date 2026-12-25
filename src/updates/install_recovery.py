from src.updates.install_abort import abort_prepared_installation
from src.updates.install_rollback import rollback_installation
from src.updates.mutex import update_mutex
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
)
from src.updates.transaction import (
    InstallTransaction,
    TransactionState,
)
from src.updates.transaction_journal import load_transaction

RECOVERY_STATES = frozenset(
    {
        TransactionState.REPLACING,
        TransactionState.REPLACED,
        TransactionState.ROLLING_BACK,
    }
)


def requires_rollback(state: TransactionState) -> bool:
    return state in RECOVERY_STATES


def recover_installation(
    transaction_id: str,
) -> InstallTransaction:
    with update_mutex() as acquired:
        if not acquired:
            raise UpdateSecurityError("Update lifecycle is busy")

        with open_update_storage() as (_, handles):
            transaction = load_transaction(
                handles["updater"],
                transaction_id,
            )

        if transaction.state == TransactionState.PREPARED:
            return abort_prepared_installation(transaction_id)

        if requires_rollback(transaction.state):
            return rollback_installation(transaction_id)

        return transaction
