import hashlib
from io import BytesIO

import pytest

from src.updates.manifest import UpdateManifest
from src.updates.verification import (
    UpdateVerificationError,
    verify_executable_stream,
)


def make_manifest(data: bytes) -> UpdateManifest:
    return UpdateManifest(
        version="0.4.0",
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def test_verify_valid_stream() -> None:
    data = b"AutoPress test executable"
    stream = BytesIO(data)
    stream.seek(5)

    verify_executable_stream(stream, make_manifest(data))

    assert stream.tell() == 0
    assert not stream.closed


@pytest.mark.parametrize(
    "data",
    [b"abc", b"abcdefghi", b"xxxxxx"],
)
def test_verify_invalid_stream(data: bytes) -> None:
    manifest = make_manifest(b"abcdef")

    with pytest.raises(UpdateVerificationError):
        verify_executable_stream(BytesIO(data), manifest)
