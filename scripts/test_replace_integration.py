import msvcrt
from pathlib import Path
from uuid import uuid4

from src.updates.file_copy import calculate_digest
from src.updates.install_files import backup_name, staged_name
from src.updates.install_identity import capture_install_identity
from src.updates.install_recovery import recover_installation
from src.updates.install_replace import replace_prepared_files
from src.updates.install_target import open_install_directory
from src.updates.mutex import update_mutex
from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)
from src.updates.security import (
    create_secure_directory,
    open_update_storage,
    validate_file_handle,
)
from src.updates.transaction import (
    InstallTransaction,
    TransactionFile,
    TransactionState,
)
from src.updates.transaction_journal import journal_name, save_transaction


def create_file(parent, name, content):
    with open_relative_binary_file(parent, name) as file:
        validate_file_handle(msvcrt.get_osfhandle(file.fileno()))
        file.write(content)
        file.flush()
        digest = calculate_digest(file)
        return TransactionFile(size=digest.size, sha256=digest.sha256)


def remove_file(parent, name):
    with open_relative_binary_file(parent, name, existing=True) as file:
        handle = msvcrt.get_osfhandle(file.fileno())
        validate_file_handle(handle)
        mark_file_for_deletion(handle)


def main():
    identifier = uuid4().hex
    directory = Path("C:/Program Files") / f"AutoPress-Test-{identifier}"
    path = directory / "AutoPress.exe"

    original = b"AutoPress original test content"
    replacement = b"AutoPress replacement test content"

    with update_mutex() as acquired:
        assert acquired

        create_secure_directory(directory)
        print("Test directory:", directory)

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            with open_install_directory(path, allow_write_sharing=True) as parent:
                identity = capture_install_identity(parent, str(path))

                original_digest = create_file(parent, "AutoPress.exe", original)
                replacement_digest = create_file(parent, staged_name(identifier), replacement)

                create_file(handles["backup"], backup_name(identifier), original)

                transaction = InstallTransaction(
                    schema_version=2,
                    transaction_id=identifier,
                    state=TransactionState.PREPARED,
                    current_version="0.3.0",
                    target_version="0.4.0",
                    installation=identity,
                    original=original_digest,
                    replacement=replacement_digest,
                )

                save_transaction(handles["updater"], transaction)

        print("PASS: Transaction prepared")

        transaction = replace_prepared_files(identifier)
        assert transaction.state == TransactionState.REPLACED
        assert path.read_bytes() == replacement
        print("PASS: Atomic replacement")

        transaction = recover_installation(identifier)
        assert transaction.state == TransactionState.ROLLED_BACK
        assert path.read_bytes() == original
        print("PASS: Interrupted installation recovered")

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            with open_install_directory(path) as parent:
                remove_file(parent, "AutoPress.exe")
                remove_file(handles["backup"], backup_name(identifier))
                remove_file(handles["updater"], journal_name(identifier))

        directory.rmdir()
        print("PASS: Test cleanup")


if __name__ == "__main__":
    main()
