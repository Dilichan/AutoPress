from io import BytesIO
from struct import pack

import pytest

from src.rendering.transport import (
    read_exact,
    read_frame,
    write_frame,
)


class PartialReader(BytesIO):
    def read(self, size: int | None = -1) -> bytes:
        limit = 3 if size is None or size < 0 else min(size, 3)
        return super().read(limit)


class PartialWriter(BytesIO):
    def write(self, data) -> int:
        return super().write(data[:3])


class FailedWriter(BytesIO):
    def write(self, data) -> int:
        return 0


def test_round_trip() -> None:
    stream = BytesIO()
    write_frame(stream, b"AutoPress", 1024)
    stream.seek(0)

    assert read_frame(stream, 1024) == b"AutoPress"


def test_multiple_frames() -> None:
    stream = BytesIO()

    for payload in (b"first", b"second", b"third"):
        write_frame(stream, payload, 1024)

    stream.seek(0)

    assert read_frame(stream, 1024) == b"first"
    assert read_frame(stream, 1024) == b"second"
    assert read_frame(stream, 1024) == b"third"
    assert read_frame(stream, 1024) is None


def test_clean_eof() -> None:
    assert read_frame(BytesIO(), 1024) is None


def test_partial_reads() -> None:
    payload = b"1234567890"
    stream = PartialReader(pack("<I", len(payload)) + payload)

    assert read_frame(stream, 1024) == payload


def test_partial_writes() -> None:
    stream = PartialWriter()
    write_frame(stream, b"1234567890", 1024)
    stream.seek(0)

    assert read_frame(stream, 1024) == b"1234567890"


def test_failed_write() -> None:
    with pytest.raises(OSError):
        write_frame(FailedWriter(), b"test", 1024)


@pytest.mark.parametrize("length", [1, 2, 3])
def test_truncated_header(length: int) -> None:
    with pytest.raises(EOFError):
        read_frame(BytesIO(b"x" * length), 1024)


def test_truncated_payload() -> None:
    with pytest.raises(EOFError):
        read_frame(BytesIO(pack("<I", 100) + b"test"), 1024)


@pytest.mark.parametrize("size", [0, 1025, 0xFFFFFFFF])
def test_invalid_frame_size(size: int) -> None:
    with pytest.raises(ValueError):
        read_frame(BytesIO(pack("<I", size)), 1024)


def test_empty_write() -> None:
    with pytest.raises(ValueError):
        write_frame(BytesIO(), b"", 1024)


def test_oversized_write() -> None:
    with pytest.raises(ValueError):
        write_frame(BytesIO(), bytes(1025), 1024)


def test_invalid_read_limit() -> None:
    with pytest.raises(ValueError):
        read_frame(BytesIO(), 0)


def test_negative_read_size() -> None:
    with pytest.raises(ValueError):
        read_exact(BytesIO(), -1)


def test_zero_read_size() -> None:
    assert read_exact(BytesIO(), 0) == b""


def test_large_frame() -> None:
    payload = bytes(1920 * 1080 * 4)
    stream = BytesIO()

    write_frame(stream, payload, len(payload))
    stream.seek(0)

    assert read_frame(stream, len(payload)) == payload
