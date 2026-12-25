import pytest

from src.updates.install_recovery import requires_rollback
from src.updates.transaction import TransactionState


@pytest.mark.parametrize(
    "state,expected",
    [
        (TransactionState.PREPARED, False),
        (TransactionState.REPLACING, True),
        (TransactionState.REPLACED, True),
        (TransactionState.CONFIRMED, False),
        (TransactionState.ROLLING_BACK, True),
        (TransactionState.ROLLED_BACK, False),
    ],
)
def test_recovery_policy(state, expected):
    assert requires_rollback(state) is expected
