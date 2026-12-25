import hashlib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.sign_release import create_manifest, sign_manifest
from src.updates.verification import verify_executable, verify_manifest


def test_create_manifest(tmp_path: Path):
    executable = tmp_path / "AutoPress.exe"
    payload = b"AutoPress release test"
    executable.write_bytes(payload)

    manifest = create_manifest(executable, "0.4.0")

    assert manifest.version == "0.4.0"
    assert manifest.size == len(payload)
    assert manifest.sha256 == hashlib.sha256(payload).hexdigest()


def test_reject_wrong_filename(tmp_path: Path):
    executable = tmp_path / "Other.exe"
    executable.write_bytes(b"test")

    with pytest.raises(ValueError):
        create_manifest(executable, "0.4.0")


def test_reject_empty_executable(tmp_path: Path):
    executable = tmp_path / "AutoPress.exe"
    executable.write_bytes(b"")

    with pytest.raises(ValueError):
        create_manifest(executable, "0.4.0")


def test_sign_and_verify_release(tmp_path: Path):
    executable = tmp_path / "AutoPress.exe"
    executable.write_bytes(b"AutoPress release test")

    key = Ed25519PrivateKey.generate()
    manifest = create_manifest(executable, "0.4.0")

    data, signature = sign_manifest(manifest, key)

    assert len(signature) == 64

    verified = verify_manifest(
        data,
        signature,
        "0.4.0",
        "0.3.0",
        key.public_key().public_bytes_raw(),
    )

    assert verified == manifest

    verify_executable(executable, verified)
