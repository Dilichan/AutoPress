import msvcrt
import os
from contextlib import nullcontext
from pathlib import Path
from uuid import uuid4

from src.updates.install_cleanup import cleanup_installation
from src.updates.install_confirm import confirm_installation
from src.updates.install_files import backup_name, staged_name
from src.updates.install_recovery import recover_installation
from src.updates.install_replace import replace_prepared_files
from src.updates.install_target import open_install_directory
from src.updates.installer import prepare_installation
from src.updates.lifecycle import discard_update
from src.updates.mutex import update_mutex
from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)
from src.updates.recovery import recover_prepared_installations
from src.updates.recovery_detection import find_pending_recovery
from src.updates.security import (
    UpdateSecurityError,
    create_secure_directory,
    open_update_storage,
    validate_file_handle,
)
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import journal_name, load_transaction, save_transaction


def write_file(parent: int, name: str, content: bytes) -> None:
    with open_relative_binary_file(parent, name) as file:
        validate_file_handle(msvcrt.get_osfhandle(file.fileno()))
        file.write(content)
        file.flush()
        os.fsync(file.fileno())


def remove_file(parent: int, name: str) -> None:
    with open_relative_binary_file(parent, name, existing=True) as file:
        handle = msvcrt.get_osfhandle(file.fileno())
        validate_file_handle(handle)
        mark_file_for_deletion(handle)


def run_test(
    *, confirm: bool, abort: bool = False, interrupted: TransactionState | None = None
) -> None:
    directory = Path("C:/Program Files") / f"AutoPress-Test-{uuid4().hex}"
    path = directory / "AutoPress.exe"

    prefix = f"update-{uuid4().hex}"
    update_name = prefix + ".part"

    original = Path("build/recovery-test/AutoPress-0.3.0.exe").read_bytes()
    replacement = Path("dist/AutoPress.exe").read_bytes()
    data = Path("dist/update.json").read_bytes()
    signature = Path("dist/update.sig").read_bytes()

    with update_mutex() as acquired:
        assert acquired

        create_secure_directory(directory)
        print("Test directory:", directory)

        with open_install_directory(path, allow_write_sharing=True) as parent:
            write_file(parent, "AutoPress.exe", original)

        with open_update_storage() as (_, handles):
            for suffix, content in (
                (".part", replacement),
                (".json", data),
                (".sig", signature),
            ):
                write_file(handles["updates"], prefix + suffix, content)

        print("PASS: Signed package created")

        with nullcontext():
            transaction = prepare_installation(
                path,
                update_name,
                "0.3.0",
                "0.4.0",
            )

            identifier = transaction.transaction_id

            assert transaction.schema_version == 3
            assert transaction.update_name == update_name
            assert transaction.state == TransactionState.PREPARED
            assert find_pending_recovery(path) is None
            assert path.read_bytes() == original

            print("PASS: Signed transaction prepared")

            if interrupted == TransactionState.REPLACING:
                transaction = transaction.model_copy(update={"state": TransactionState.REPLACING})
                with open_update_storage(updater_write_sharing=True) as (_, handles):
                    save_transaction(handles["updater"], transaction, replace=True)

                transaction = recover_installation(identifier)
                assert transaction.state == TransactionState.ROLLED_BACK
                assert path.read_bytes() == original
                print("PASS: Interrupted replacement recovered")

            elif abort:
                assert recover_prepared_installations() >= 1
                transaction = recover_installation(identifier)

                assert transaction.state == TransactionState.ABORTED
                assert path.read_bytes() == original

                print("PASS: Prepared installation aborted")

                recovered = recover_installation(identifier)
                assert recovered == transaction

                print("PASS: Repeated abort is safe")

                try:
                    replace_prepared_files(identifier)
                except UpdateSecurityError:
                    print("PASS: Aborted installation rejected")
                else:
                    raise AssertionError("Aborted installation accepted")

                assert path.read_bytes() == original

            else:
                transaction = replace_prepared_files(identifier)

                assert transaction.state == TransactionState.REPLACED
                assert find_pending_recovery(path) == transaction
                print("PASS: Pending recovery detected")
                assert path.read_bytes() == replacement

                print("PASS: Verified atomic replacement")

                if interrupted == TransactionState.ROLLING_BACK:
                    transaction = transaction.model_copy(
                        update={"state": TransactionState.ROLLING_BACK}
                    )
                    with open_update_storage(updater_write_sharing=True) as (_, handles):
                        save_transaction(handles["updater"], transaction, replace=True)

                if confirm:
                    transaction = confirm_installation(
                        identifier,
                        "0.4.0",
                        path,
                    )

                    assert transaction.state == TransactionState.CONFIRMED
                    assert path.read_bytes() == replacement

                    print("PASS: Installation confirmed")

                    recovered = recover_installation(identifier)
                    assert recovered.state == TransactionState.CONFIRMED

                    print("PASS: Confirmed installation preserved")

                else:
                    transaction = recover_installation(identifier)

                    assert transaction.state == TransactionState.ROLLED_BACK
                    assert path.read_bytes() == original

                    print("PASS: Interrupted installation rolled back")

                    recovered = recover_installation(identifier)
                    assert recovered.state == TransactionState.ROLLED_BACK

                    print("PASS: Repeated recovery is safe")

        assert find_pending_recovery(path) is None
        cleanup_installation(identifier)
        assert find_pending_recovery(path) is None
        cleanup_installation(identifier)
        assert not (directory / staged_name(identifier)).exists()
        print("PASS: Repeated transaction cleanup is safe")

        with open_update_storage(updater_write_sharing=True) as (_, handles):
            assert not (_ / "backup" / backup_name(identifier)).exists()
            loaded = load_transaction(handles["updater"], identifier)
            assert loaded == transaction

            remove_file(handles["updater"], journal_name(identifier))

        with open_install_directory(path) as parent:
            remove_file(parent, "AutoPress.exe")

        discard_update(update_name)
        directory.rmdir()

        print("PASS: Cleanup completed")


def main() -> None:
    print("=== CONFIRMATION TEST ===")
    run_test(confirm=True)

    print("=== RECOVERY TEST ===")
    run_test(confirm=False)

    print("=== ABORT TEST ===")
    run_test(confirm=False, abort=True)

    print("=== INTERRUPTED REPLACEMENT TEST ===")
    run_test(confirm=False, interrupted=TransactionState.REPLACING)

    print("=== INTERRUPTED ROLLBACK TEST ===")
    run_test(confirm=False, interrupted=TransactionState.ROLLING_BACK)

    print("PASS: All integration scenarios completed")


if __name__ == "__main__":
    main()

