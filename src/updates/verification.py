import hashlib
import hmac
from pathlib import Path
from typing import BinaryIO

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import ValidationError

from src.updates.manifest import UpdateManifest
from src.updates.public_key import PUBLIC_KEY_HEX
from src.updates.versioning import is_newer

MAX_MANIFEST_SIZE = 64 * 1024
SIGNATURE_SIZE = 64
CHUNK_SIZE = 1024 * 1024


class UpdateVerificationError(ValueError):
    pass


def verify_manifest(
    data: bytes,
    signature: bytes,
    expected_version: str,
    current_version: str,
    public_key: bytes | None = None,
) -> UpdateManifest:
    manifest = verify_release_manifest(data, signature, expected_version, public_key)
    if not is_newer(manifest.version, current_version):
        raise UpdateVerificationError("Update is not newer than installed version")
    return manifest


def verify_release_manifest(
    data: bytes,
    signature: bytes,
    expected_version: str,
    public_key: bytes | None = None,
) -> UpdateManifest:
    if not 0 < len(data) <= MAX_MANIFEST_SIZE:
        raise UpdateVerificationError("Invalid manifest size")

    if len(signature) != SIGNATURE_SIZE:
        raise UpdateVerificationError("Invalid signature size")

    key_bytes = bytes.fromhex(PUBLIC_KEY_HEX) if public_key is None else public_key

    try:
        key = Ed25519PublicKey.from_public_bytes(key_bytes)
        key.verify(signature, data)
    except (InvalidSignature, ValueError) as error:
        raise UpdateVerificationError("Invalid manifest signature or key") from error

    try:
        manifest = UpdateManifest.model_validate_json(data)
    except ValidationError as error:
        raise UpdateVerificationError("Invalid manifest structure") from error

    if manifest.version != expected_version:
        raise UpdateVerificationError("Release version mismatch")

    return manifest


def verify_executable_stream(
    file: BinaryIO,
    manifest: UpdateManifest,
) -> None:
    digest = hashlib.sha256()
    total = 0

    file.seek(0)

    while chunk := file.read(CHUNK_SIZE):
        total += len(chunk)

        if total > manifest.size:
            raise UpdateVerificationError("Executable exceeds expected size")

        digest.update(chunk)

    if total != manifest.size:
        raise UpdateVerificationError("Executable size mismatch")

    if not hmac.compare_digest(digest.hexdigest(), manifest.sha256):
        raise UpdateVerificationError("Executable SHA-256 mismatch")

    file.seek(0)


def verify_executable(path: Path, manifest: UpdateManifest) -> None:
    with path.open("rb") as file:
        verify_executable_stream(file, manifest)
