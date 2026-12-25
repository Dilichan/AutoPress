import msvcrt
import re
from contextlib import ExitStack, contextmanager, nullcontext

from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)
from src.updates.security import (
    UpdateSecurityError,
    open_update_storage,
    validate_directory_handle,
    validate_file_handle,
)
from src.updates.verification import (
    verify_executable_stream,
    verify_manifest,
)

UPDATE_NAME = re.compile(r"update-[0-9a-f]{32}\.part")
MAX_MANIFEST_SIZE = 64 * 1024
SIGNATURE_SIZE = 64


def validate_update_name(name: str) -> str:
    if not UPDATE_NAME.fullmatch(name):
        raise UpdateSecurityError("Invalid update filename")

    return name.removesuffix(".part")


@contextmanager
def open_verified_update(
    name: str,
    expected_version: str,
    current_version: str,
    *,
    parent_handle: int | None = None,
):
    prefix = validate_update_name(name)

    storage = (
        open_update_storage()
        if parent_handle is None
        else nullcontext((None, {"updates": parent_handle}))
    )

    with storage as (_, handles):
        parent = handles["updates"]
        validate_directory_handle(parent, strict=True)

        with ExitStack() as stack:

            def open_file(suffix: str):
                file = stack.enter_context(
                    open_relative_binary_file(
                        parent,
                        prefix + suffix,
                        existing=True,
                    )
                )

                validate_file_handle(msvcrt.get_osfhandle(file.fileno()))

                return file

            executable = open_file(".part")
            manifest_file = open_file(".json")
            signature_file = open_file(".sig")

            data = manifest_file.read(MAX_MANIFEST_SIZE + 1)
            signature = signature_file.read(SIGNATURE_SIZE + 1)

            manifest = verify_manifest(
                data,
                signature,
                expected_version,
                current_version,
            )

            verify_executable_stream(executable, manifest)

            yield executable, manifest


def discard_update(name: str) -> None:
    prefix = validate_update_name(name)

    with open_update_storage() as (_, handles):
        parent = handles["updates"]
        validate_directory_handle(parent, strict=True)

        with ExitStack() as stack:
            opened: list[int] = []

            for suffix in (".part", ".json", ".sig"):
                try:
                    file = stack.enter_context(
                        open_relative_binary_file(
                            parent,
                            prefix + suffix,
                            existing=True,
                        )
                    )
                except OSError as error:
                    if error.winerror == 2:
                        continue
                    raise

                handle = msvcrt.get_osfhandle(file.fileno())
                validate_file_handle(handle)
                opened.append(handle)

            for handle in opened:
                mark_file_for_deletion(handle)
