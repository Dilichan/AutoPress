from uuid import uuid4

import pytest

from src.updates.install_identity import InstallIdentity
from src.updates.transaction import (
    InstallTransaction,
    TransactionFile,
    TransactionState,
    transition,
)


@pytest.fixture
def transaction():
    return InstallTransaction(
        schema_version=2,
        transaction_id=uuid4().hex,
        state=TransactionState.PREPARED,
        current_version="0.3.0",
        target_version="0.4.0",
        installation=InstallIdentity(
            install_path="C:/Program Files/AutoPress/AutoPress.exe",
            volume_serial=123,
            directory_file_id=456,
        ),
        original=TransactionFile(size=100, sha256="a" * 64),
        replacement=TransactionFile(size=200, sha256="b" * 64),
    )


def test_successful_installation(transaction):
    for state in (
        TransactionState.REPLACING,
        TransactionState.REPLACED,
        TransactionState.CONFIRMED,
    ):
        transaction = transition(transaction, state)

    assert transaction.state == TransactionState.CONFIRMED


def test_rollback(transaction):
    for state in (
        TransactionState.REPLACING,
        TransactionState.ROLLING_BACK,
        TransactionState.ROLLED_BACK,
    ):
        transaction = transition(transaction, state)

    assert transaction.state == TransactionState.ROLLED_BACK


@pytest.mark.parametrize(
    "state",
    [
        TransactionState.CONFIRMED,
        TransactionState.REPLACED,
        TransactionState.ROLLED_BACK,
    ],
)
def test_invalid_transition(transaction, state):
    with pytest.raises(ValueError):
        transition(transaction, state)


def test_serialization(transaction):
    restored = InstallTransaction.model_validate_json(transaction.model_dump_json())

    assert restored == transaction


def test_transition_preserves_original(transaction):
    updated = transition(transaction, TransactionState.REPLACING)

    assert transaction.state == TransactionState.PREPARED
    assert updated.state == TransactionState.REPLACING
    assert updated.original == transaction.original
    assert updated.replacement == transaction.replacement


@pytest.mark.parametrize("version", ["0.3.0", "0.2.0"])
def test_reject_non_newer_version(transaction, version):
    data = transaction.model_dump()
    data["target_version"] = version

    with pytest.raises(ValueError):
        InstallTransaction.model_validate(data)


def test_reject_identical_executable(transaction):
    data = transaction.model_dump()
    data["replacement"] = data["original"]

    with pytest.raises(ValueError):
        InstallTransaction.model_validate(data)


def test_transaction_requires_installation(transaction):
    data = transaction.model_dump()
    del data["installation"]

    with pytest.raises(ValueError):
        InstallTransaction.model_validate(data)


def test_transaction_rejects_legacy_schema(transaction):
    data = transaction.model_dump()
    data["schema_version"] = 1

    with pytest.raises(ValueError):
        InstallTransaction.model_validate(data)
