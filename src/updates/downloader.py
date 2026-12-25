import hashlib
import hmac
from collections.abc import Callable
from pathlib import Path
from tempfile import mkdtemp
from threading import Event
from time import monotonic

from src.updates.models import ReleaseInfo
from src.updates.transport import open_download
from src.updates.verification import (
    UpdateVerificationError,
    verify_executable,
    verify_manifest,
)

CHUNK_SIZE = 256 * 1024
DOWNLOAD_TIMEOUT = 600
MAX_MANIFEST_SIZE = 64 * 1024
MAX_EXECUTABLE_SIZE = 200 * 1024 * 1024


class DownloadCancelled(RuntimeError):
    pass


def check_cancel(cancel: Event, deadline: float) -> None:
    if cancel.is_set():
        raise DownloadCancelled("Update download cancelled")

    if monotonic() >= deadline:
        raise TimeoutError("Update download timed out")


def download_bytes(
    url: str,
    expected_size: int,
    limit: int,
    cancel: Event,
) -> bytes:
    if not 0 < expected_size <= limit:
        raise UpdateVerificationError("Invalid download size")

    deadline = monotonic() + DOWNLOAD_TIMEOUT
    check_cancel(cancel, deadline)

    data = bytearray()

    with open_download(url) as response:
        while True:
            check_cancel(cancel, deadline)

            chunk = response.read(min(CHUNK_SIZE, expected_size - len(data) + 1))

            if not chunk:
                break

            data.extend(chunk)

            if len(data) > expected_size:
                raise UpdateVerificationError("Download exceeds expected size")

    check_cancel(cancel, deadline)

    if len(data) != expected_size:
        raise UpdateVerificationError("Incomplete download")

    return bytes(data)


def download_update(
    release: ReleaseInfo,
    current_version: str,
    directory: Path,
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

    if manifest.size != release.executable.size or manifest.size > MAX_EXECUTABLE_SIZE:
        raise UpdateVerificationError("Release asset size mismatch")

    directory.mkdir(parents=True, exist_ok=True)

    staging = Path(mkdtemp(prefix="update-", dir=directory))
    partial = staging / "AutoPress.exe.part"
    target = staging / "AutoPress.exe"

    digest = hashlib.sha256()
    received = 0
    deadline = monotonic() + DOWNLOAD_TIMEOUT

    try:
        check_cancel(cancel, deadline)

        with open_download(release.executable.url) as response:
            with partial.open("xb") as file:
                while True:
                    check_cancel(cancel, deadline)

                    chunk = response.read(CHUNK_SIZE)

                    if not chunk:
                        break

                    received += len(chunk)

                    if received > manifest.size:
                        raise UpdateVerificationError("Executable exceeds expected size")

                    file.write(chunk)
                    digest.update(chunk)

                    if progress is not None:
                        progress(received, manifest.size)

        check_cancel(cancel, deadline)

        if received != manifest.size:
            raise UpdateVerificationError("Incomplete executable download")

        if not hmac.compare_digest(digest.hexdigest(), manifest.sha256):
            raise UpdateVerificationError("Executable SHA-256 mismatch")

        verify_executable(partial, manifest)

        (staging / "update.json").write_bytes(data)
        (staging / "update.sig").write_bytes(signature)

        partial.replace(target)

        return target

    except BaseException:
        partial.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        (staging / "update.json").unlink(missing_ok=True)
        (staging / "update.sig").unlink(missing_ok=True)
        staging.rmdir()
        raise
