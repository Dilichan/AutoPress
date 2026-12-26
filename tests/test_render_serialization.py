from dataclasses import replace
from struct import pack_into

import pytest

from src.rendering.protocol import (
    RenderRequest,
    decode_request,
    encode_request,
)


def request() -> RenderRequest:
    return RenderRequest(
        request_id=42,
        width=1280,
        height=720,
        pixel_ratio=1.25,
        points=((100.125, -200.75), (1100.5, 100.25)),
    )


def test_round_trip() -> None:
    original = request()
    assert decode_request(encode_request(original)) == original


def test_empty_trajectory() -> None:
    original = replace(request(), points=())
    assert decode_request(encode_request(original)) == original


def test_large_trajectory() -> None:
    original = replace(
        request(),
        points=tuple((float(i), -float(i)) for i in range(100_000)),
    )
    assert decode_request(encode_request(original)) == original


def test_invalid_magic() -> None:
    data = encode_request(request())

    with pytest.raises(ValueError):
        decode_request(b"FAIL" + data[4:])


def test_invalid_version() -> None:
    data = bytearray(encode_request(request()))
    pack_into("<H", data, 4, 65535)

    with pytest.raises(ValueError):
        decode_request(bytes(data))


@pytest.mark.parametrize("length", [0, 1, 4, 16, 30])
def test_truncated_header(length: int) -> None:
    with pytest.raises(ValueError):
        decode_request(encode_request(request())[:length])


def test_truncated_payload() -> None:
    with pytest.raises(ValueError):
        decode_request(encode_request(request())[:-1])


def test_trailing_payload() -> None:
    with pytest.raises(ValueError):
        decode_request(encode_request(request()) + b"extra")


def test_invalid_point_count() -> None:
    data = bytearray(encode_request(request()))
    pack_into("<I", data, 30, 1_000_001)

    with pytest.raises(ValueError):
        decode_request(bytes(data))


def test_request_id_overflow() -> None:
    with pytest.raises(ValueError):
        replace(request(), request_id=2**64)
