import hashlib
import msvcrt
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.updates.file_copy import calculate_digest
from src.updates.install_files import backup_name, staged_name
from src.updates.install_target import open_install_directory
from src.updates.installer import prepare_installation
from src.updates.lifecycle import discard_update
from src.updates.manifest import UpdateManifest
from src.updates.mutex import update_mutex
from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)
from src.updates.security import open_update_storage, validate_file_handle
from src.updates.transaction import TransactionState
from src.updates.transaction_journal import journal_name, load_transaction


def remove_file(parent: int, name: str) -> None:
    with open_relative_binary_file(parent, name, existing=True) as file:
        handle = msvcrt.get_osfhandle(file.fileno())
        validate_file_handle(handle)
        mark_file_for_deletion(handle)


def main() -> None:
    path = Path("C:/Program Files/AutoPress-UpdateTest/AutoPress.exe")
    prefix = f"update-{uuid4().hex}"
    update_name = prefix + ".part"

    payload = b"AutoPress integration test payload"
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes_raw()

    manifest = UpdateManifest(
        version="0.4.0",
        size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )

    data = manifest.model_dump_json().encode("utf-8")
    signature = private_key.sign(data)

    with update_mutex() as acquired:
        assert acquired

        with open_update_storage() as (_, handles):
            for suffix, content in (
                (".part", payload),
                (".json", data),
                (".sig", signature),
            ):
                with open_relative_binary_file(
                    handles["updates"],
                    prefix + suffix,
                ) as file:
                    validate_file_handle(msvcrt.get_osfhandle(file.fileno()))
                    file.write(content)
                    file.flush()
                    os.fsync(file.fileno())

        print("PASS: Signed test update created")

        try:
            with patch(
                "src.updates.verification.PUBLIC_KEY_HEX",
                public_key.hex(),
            ):
                transaction = prepare_installation(
                    path,
                    update_name,
                    "0.3.0",
                    "0.4.0",
                )

            print("PASS: Installation prepared")

            identifier = transaction.transaction_id

            with open_update_storage(updater_write_sharing=True) as (_, handles):
                with open_install_directory(
                    path,
                    allow_write_sharing=True,
                ) as parent:
                    try:
                        loaded = load_transaction(
                            handles["updater"],
                            identifier,
                        )

                        assert loaded == transaction
                        assert loaded.state == TransactionState.PREPARED
                        print("PASS: Transaction journal verified")

                        with open_relative_binary_file(
                            handles["backup"],
                            backup_name(identifier),
                            existing=True,
                        ) as backup:
                            digest = calculate_digest(backup)
                            assert digest.sha256 == loaded.original.sha256
                            assert digest.size == loaded.original.size

                        print("PASS: Original backup verified")

                        with open_relative_binary_file(
                            parent,
                            staged_name(identifier),
                            existing=True,
                        ) as staged:
                            assert staged.read() == payload

                        print("PASS: Staged replacement verified")

                        with open_relative_binary_file(
                            parent,
                            "AutoPress.exe",
                            existing=True,
                            read_only=True,
                        ) as original:
                            digest = calculate_digest(original)
                            assert digest.sha256 == loaded.original.sha256
                            assert digest.size == loaded.original.size

                        print("PASS: Original executable unchanged")

                    finally:
                        remove_file(parent, staged_name(identifier))
                        remove_file(handles["backup"], backup_name(identifier))
                        remove_file(handles["updater"], journal_name(identifier))

            print("PASS: Transaction cleanup")

        finally:
            discard_update(update_name)

        print("PASS: Update cleanup")


if __name__ == "__main__":
    main()
