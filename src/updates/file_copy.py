import hashlib
import hmac
import os
from dataclasses import dataclass
from typing import BinaryIO

CHUNK_SIZE = 1024 * 1024
MAX_FILE_SIZE = 200 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class FileDigest:
    size: int
    sha256: str


def calculate_digest(file: BinaryIO) -> FileDigest:
    digest = hashlib.sha256()
    size = 0

    file.seek(0)

    while chunk := file.read(CHUNK_SIZE):
        size += len(chunk)

        if size > MAX_FILE_SIZE:
            raise ValueError("File exceeds maximum size")

        digest.update(chunk)

    file.seek(0)

    if size == 0:
        raise ValueError("Empty file")

    return FileDigest(size, digest.hexdigest())


def copy_verified(
    source: BinaryIO,
    destination: BinaryIO,
    expected: FileDigest,
) -> FileDigest:
    if not 0 < expected.size <= MAX_FILE_SIZE:
        raise ValueError("Invalid expected file size")

    source.seek(0)
    destination.seek(0)
    destination.truncate(0)

    digest = hashlib.sha256()
    size = 0

    while chunk := source.read(CHUNK_SIZE):
        size += len(chunk)

        if size > expected.size:
            raise ValueError("Source exceeds expected size")

        if destination.write(chunk) != len(chunk):
            raise OSError("Incomplete file write")

        digest.update(chunk)

    if size != expected.size:
        raise ValueError("Source size mismatch")

    if not hmac.compare_digest(digest.hexdigest(), expected.sha256):
        raise ValueError("Source SHA-256 mismatch")

    destination.flush()
    os.fsync(destination.fileno())

    actual = calculate_digest(destination)

    if actual != expected:
        raise ValueError("Destination integrity mismatch")

    source.seek(0)

    return actual
