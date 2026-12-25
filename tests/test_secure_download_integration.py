import hashlib
from io import BytesIO
from threading import Event

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.updates import secure_downloader, verification
from src.updates.lifecycle import discard_update, open_verified_update
from src.updates.manifest import UpdateManifest
from src.updates.models import ReleaseAsset, ReleaseInfo
from src.updates.security import is_elevated

pytestmark = pytest.mark.skipif(
    not is_elevated(),
    reason="Administrator privileges required",
)


def test_secure_download_integration(monkeypatch):
    payload = b"AutoPress integration test"

    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes_raw()

    monkeypatch.setattr(verification, "PUBLIC_KEY_HEX", public_key.hex())

    manifest = UpdateManifest(
        version="0.4.0",
        size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )

    data = manifest.model_dump_json().encode()
    signature = private_key.sign(data)

    release = ReleaseInfo(
        version="0.4.0",
        title="Integration test",
        notes="",
        executable=ReleaseAsset("AutoPress.exe", "exe", len(payload)),
        manifest=ReleaseAsset("update.json", "manifest", len(data)),
        signature=ReleaseAsset("update.sig", "signature", len(signature)),
    )

    responses = {
        "exe": payload,
        "manifest": data,
        "signature": signature,
    }

    monkeypatch.setattr(
        secure_downloader,
        "download_bytes",
        lambda url, size, limit, cancel: responses[url],
    )

    monkeypatch.setattr(
        secure_downloader,
        "open_download",
        lambda url: BytesIO(responses[url]),
    )

    path = secure_downloader.download_secure_update(release, "0.3.0", Event())

    try:
        assert path.read_bytes() == payload
        assert path.with_suffix(".json").read_bytes() == data
        assert path.with_suffix(".sig").read_bytes() == signature

        with open_verified_update(path.name, "0.4.0", "0.3.0") as (file, verified):
            assert file.read() == payload
            assert verified.version == "0.4.0"

    finally:
        discard_update(path.name)

    for suffix in (".part", ".json", ".sig"):
        assert not path.with_suffix(suffix).exists()
