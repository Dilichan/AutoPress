import subprocess
import time
from pathlib import Path
from uuid import uuid4

from scripts.test_pe_integration import write_file
from src.updates.install_replace import replace_prepared_files
from src.updates.install_target import open_install_directory
from src.updates.installer import prepare_installation
from src.updates.mutex import update_mutex
from src.updates.security import create_secure_directory, open_update_storage
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import load_transaction


def main() -> None:
    directory = Path("C:/Program Files") / f"AutoPress-Recovery-{uuid4().hex}"
    path = directory / "AutoPress.exe"
    prefix = f"update-{uuid4().hex}"

    original = Path("build/recovery-test/AutoPress-0.3.0.exe").read_bytes()
    replacement = Path("dist/AutoPress.exe").read_bytes()

    with update_mutex() as acquired:
        assert acquired

        create_secure_directory(directory)

        with open_install_directory(path, allow_write_sharing=True) as parent:
            write_file(parent, "AutoPress.exe", original)

        with open_update_storage() as (_, handles):
            for suffix, content in (
                (".part", replacement),
                (".json", Path("dist/update.json").read_bytes()),
                (".sig", Path("dist/update.sig").read_bytes()),
            ):
                write_file(handles["updates"], prefix + suffix, content)

        transaction = prepare_installation(
            path,
            prefix + ".part",
            "0.3.0",
            "0.4.0",
        )

        identifier = transaction.transaction_id
        transaction = replace_prepared_files(identifier)

        assert transaction.state == TransactionState.REPLACED
        assert path.read_bytes() == replacement

    print("PASS: Interrupted update prepared", flush=True)
    print("Installation:", path, flush=True)
    print("Transaction:", identifier, flush=True)

    process = subprocess.Popen([str(path)], cwd=directory)

    print("Application PID:", process.pid, flush=True)

    deadline = time.monotonic() + 180

    while time.monotonic() < deadline:
        with update_mutex() as acquired:
            if acquired:
                with open_update_storage() as (_, handles):
                    transaction = load_transaction(
                        handles["updater"],
                        identifier,
                    )

                if transaction.state == TransactionState.ROLLED_BACK:
                    assert path.read_bytes() == original
                    print("PASS: Automatic rollback completed", flush=True)
                    print("PASS: Original executable restored", flush=True)
                    print("Test directory:", directory, flush=True)
                    return

        time.sleep(0.5)

    raise TimeoutError("Automatic recovery did not complete")


if __name__ == "__main__":
    main()
