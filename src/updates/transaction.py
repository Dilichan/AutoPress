from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.updates.install_identity import InstallIdentity
from src.updates.versioning import is_newer, parse_version


class TransactionState(StrEnum):
    PREPARED = "prepared"
    ABORTED = "aborted"
    REPLACING = "replacing"
    REPLACED = "replaced"
    CONFIRMED = "confirmed"
    ROLLING_BACK = "rolling_back"
    ROLLED_BACK = "rolled_back"


class TransactionFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    size: int = Field(gt=0, le=200 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class InstallTransaction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[2, 3]
    transaction_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    state: TransactionState

    current_version: str
    target_version: str

    update_name: str | None = Field(default=None, pattern=r"^update-[0-9a-f]{32}\.part$")

    installation: InstallIdentity

    original: TransactionFile
    replacement: TransactionFile

    @field_validator("current_version", "target_version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        normalized = ".".join(str(part) for part in parse_version(value))

        if normalized != value:
            raise ValueError("Non-canonical version")

        return value

    @model_validator(mode="after")
    def validate_transaction(self) -> "InstallTransaction":
        if self.schema_version == 3 and self.update_name is None:
            raise ValueError("Signed update reference is required")

        if self.schema_version == 2 and self.update_name is not None:
            raise ValueError("Unexpected update reference")

        if not is_newer(self.target_version, self.current_version):
            raise ValueError("Target version must be newer")

        if self.original.sha256 == self.replacement.sha256:
            raise ValueError("Replacement executable is identical")

        return self


ALLOWED_TRANSITIONS = {
    TransactionState.PREPARED: frozenset(
        {
            TransactionState.REPLACING,
            TransactionState.ABORTED,
        }
    ),
    TransactionState.REPLACING: frozenset(
        {
            TransactionState.REPLACED,
            TransactionState.ROLLING_BACK,
        }
    ),
    TransactionState.REPLACED: frozenset(
        {
            TransactionState.CONFIRMED,
            TransactionState.ROLLING_BACK,
        }
    ),
    TransactionState.ROLLING_BACK: frozenset(
        {
            TransactionState.ROLLED_BACK,
        }
    ),
    TransactionState.CONFIRMED: frozenset(),
    TransactionState.ABORTED: frozenset(),
    TransactionState.ROLLED_BACK: frozenset(),
}


def transition(
    transaction: InstallTransaction,
    state: TransactionState,
) -> InstallTransaction:
    if state not in ALLOWED_TRANSITIONS[transaction.state]:
        raise ValueError("Invalid installation state transition")

    return transaction.model_copy(update={"state": state})
