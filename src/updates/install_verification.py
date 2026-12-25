from src.updates.lifecycle import open_verified_update
from src.updates.security import UpdateSecurityError
from src.updates.transaction import InstallTransaction


def verify_transaction_package(
    transaction: InstallTransaction,
    parent_handle: int,
) -> None:
    if transaction.schema_version != 3:
        raise UpdateSecurityError("Unsupported installation transaction")

    if transaction.update_name is None:
        raise UpdateSecurityError("Missing signed update reference")

    with open_verified_update(
        transaction.update_name,
        transaction.target_version,
        transaction.current_version,
        parent_handle=parent_handle,
    ) as (_, manifest):
        if (
            manifest.size != transaction.replacement.size
            or manifest.sha256 != transaction.replacement.sha256
        ):
            raise UpdateSecurityError("Signed package does not match installation transaction")
