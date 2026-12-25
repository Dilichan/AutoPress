import hashlib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from src.updates.manifest import UpdateManifest
from src.updates.verification import (
    UpdateVerificationError,
    verify_executable,
    verify_manifest,
)

PAYLOAD = b"AutoPress test executable"


def make_manifest(version: str = "0.4.0") -> UpdateManifest:
    return UpdateManifest(
        version=version,
        size=len(PAYLOAD),
        sha256=hashlib.sha256(PAYLOAD).hexdigest(),
    )


def make_signed_manifest(version: str = "0.4.0"):
    key = Ed25519PrivateKey.generate()
    data = make_manifest(version).model_dump_json().encode("utf-8")
    signature = key.sign(data)
    public_key = key.public_key().public_bytes_raw()

    return data, signature, public_key


def test_valid_signature():
    data, signature, key = make_signed_manifest()

    manifest = verify_manifest(data, signature, "0.4.0", "0.3.0", key)

    assert manifest.version == "0.4.0"


def test_modified_manifest():
    data, signature, key = make_signed_manifest()
    data = data.replace(b"0.4.0", b"0.5.0")

    with pytest.raises(UpdateVerificationError):
        verify_manifest(data, signature, "0.5.0", "0.3.0", key)


def test_invalid_signature():
    data, signature, key = make_signed_manifest()
    signature = bytes([signature[0] ^ 1]) + signature[1:]

    with pytest.raises(UpdateVerificationError):
        verify_manifest(data, signature, "0.4.0", "0.3.0", key)


def test_wrong_public_key():
    data, signature, _ = make_signed_manifest()
    wrong_key = Ed25519PrivateKey.generate().public_key().public_bytes_raw()

    with pytest.raises(UpdateVerificationError):
        verify_manifest(data, signature, "0.4.0", "0.3.0", wrong_key)


def test_truncated_signature():
    data, signature, key = make_signed_manifest()

    with pytest.raises(UpdateVerificationError):
        verify_manifest(data, signature[:-1], "0.4.0", "0.3.0", key)


def test_version_mismatch():
    data, signature, key = make_signed_manifest()

    with pytest.raises(UpdateVerificationError):
        verify_manifest(data, signature, "0.5.0", "0.3.0", key)


@pytest.mark.parametrize("version", ["0.2.0", "0.3.0"])
def test_reject_old_or_current_version(version):
    data, signature, key = make_signed_manifest(version)

    with pytest.raises(UpdateVerificationError):
        verify_manifest(data, signature, version, "0.3.0", key)


@pytest.mark.parametrize("version", ["v0.4.0", "0.4", "0.4.0-beta"])
def test_invalid_manifest_version(version):
    with pytest.raises(ValidationError):
        make_manifest(version)


def test_valid_executable(tmp_path: Path):
    path = tmp_path / "AutoPress.exe"
    path.write_bytes(PAYLOAD)

    verify_executable(path, make_manifest())


def test_modified_executable(tmp_path: Path):
    path = tmp_path / "AutoPress.exe"
    path.write_bytes(b"X" * len(PAYLOAD))

    with pytest.raises(UpdateVerificationError):
        verify_executable(path, make_manifest())


def test_truncated_executable(tmp_path: Path):
    path = tmp_path / "AutoPress.exe"
    path.write_bytes(PAYLOAD[:-1])

    with pytest.raises(UpdateVerificationError):
        verify_executable(path, make_manifest())


def test_oversized_executable(tmp_path: Path):
    path = tmp_path / "AutoPress.exe"
    path.write_bytes(PAYLOAD + b"extra")

    with pytest.raises(UpdateVerificationError):
        verify_executable(path, make_manifest())


def test_empty_manifest():
    _, signature, key = make_signed_manifest()

    with pytest.raises(UpdateVerificationError):
        verify_manifest(b"", signature, "0.4.0", "0.3.0", key)


def test_oversized_manifest():
    _, signature, key = make_signed_manifest()

    with pytest.raises(UpdateVerificationError):
        verify_manifest(b"x" * 65537, signature, "0.4.0", "0.3.0", key)
