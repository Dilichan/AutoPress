import logging
import msvcrt
import os
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import uuid4

from src.updates.downloader import (
    CHUNK_SIZE,
    DOWNLOAD_TIMEOUT,
    MAX_MANIFEST_SIZE,
    check_cancel,
    download_bytes,
)
from src.updates.models import ReleaseInfo
from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)
from src.updates.security import (
    open_update_storage,
    validate_file_handle,
)
from src.updates.transport import open_download
from src.updates.verification import (
    UpdateVerificationError,
    verify_executable_stream,
    verify_manifest,
)

logger = logging.getLogger("autopress.updates")


def download_secure_update(
    release: ReleaseInfo,
    current_version: str,
    cancel: Event,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    data = download_bytes(
        release.manifest.url,
        release.manifest.size,
        MAX_MANIFEST_SIZE,
        cancel,
    )

    signature = download_bytes(
        release.signature.url,
        release.signature.size,
        64,
        cancel,
    )

    manifest = verify_manifest(
        data,
        signature,
        release.version,
        current_version,
    )

    if manifest.size != release.executable.size:
        raise UpdateVerificationError("Release asset size mismatch")

    prefix = "update-" + uuid4().hex
    filename = prefix + ".part"
    deadline = monotonic() + DOWNLOAD_TIMEOUT
    received = 0

    with open_update_storage() as (root, handles):
        parent = handles["updates"]

        with ExitStack() as stack:
            files: list[int] = []

            def create(name: str):
                file = stack.enter_context(open_relative_binary_file(parent, name))

                handle = msvcrt.get_osfhandle(file.fileno())
                files.append(handle)
                validate_file_handle(handle)

                return file

            try:
                check_cancel(cancel, deadline)
                executable = create(filename)

                with open_download(release.executable.url) as response:
                    while True:
                        check_cancel(cancel, deadline)

                        chunk = response.read(CHUNK_SIZE)

                        if not chunk:
                            break

                        received += len(chunk)

                        if received > manifest.size:
                            raise UpdateVerificationError("Executable exceeds expected size")

                        executable.write(chunk)

                        if progress is not None:
                            progress(received, manifest.size)

                executable.flush()
                os.fsync(executable.fileno())

                verify_executable_stream(executable, manifest)

                manifest_file = create(prefix + ".json")
                manifest_file.write(data)
                manifest_file.flush()
                os.fsync(manifest_file.fileno())

                signature_file = create(prefix + ".sig")
                signature_file.write(signature)
                signature_file.flush()
                os.fsync(signature_file.fileno())

                for handle in files:
                    validate_file_handle(handle)

                check_cancel(cancel, deadline)

            except BaseException:
                for handle in reversed(files):
                    try:
                        mark_file_for_deletion(handle)
                    except OSError:
                        logger.exception("Unable to remove incomplete update file")
                raise

    return root / "updates" / filename
