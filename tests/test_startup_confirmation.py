import pytest

from src.updates.startup_confirmation import confirmation_transaction

TRANSACTION_ID = "a" * 32


def test_normal_startup() -> None:
    assert confirmation_transaction([]) is None


def test_valid_confirmation() -> None:
    assert confirmation_transaction(["--confirm-update", TRANSACTION_ID]) == TRANSACTION_ID


@pytest.mark.parametrize(
    "arguments",
    [
        ["--confirm-update"],
        ["--confirm-update", ""],
        ["--confirm-update", "../invalid"],
        ["--confirm-update", "a" * 31],
        ["--confirm-update", "a" * 33],
        ["--confirm-update", TRANSACTION_ID, "extra"],
        ["extra", "--confirm-update", TRANSACTION_ID],
    ],
)
def test_invalid_confirmation(arguments: list[str]) -> None:
    with pytest.raises((ValueError, RuntimeError)):
        confirmation_transaction(arguments)
