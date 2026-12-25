import pytest

from src.updates.security import UpdateSecurityError
from src.updates.transaction_journal import journal_name


def test_journal_name():
    identifier = "a" * 32

    assert journal_name(identifier) == f"transaction-{identifier}.json"


@pytest.mark.parametrize(
    "identifier",
    [
        "",
        "../transaction",
        "..",
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "g" * 32,
        "test:stream",
        "C:\\Windows",
    ],
)
def test_invalid_journal_identifier(identifier):
    with pytest.raises(UpdateSecurityError):
        journal_name(identifier)
