from dataclasses import replace
from struct import pack_into

import pytest

from src.rendering.protocol import (
    RESPONSE_HEADER,
    RenderResponse,
    decode_response,
    encode_response,
)


def response() -> RenderResponse:
    return RenderResponse(
        request_id=42,
        width=2,
        height=2,
        pixels=bytes([0, 0, 0, 0] * 4),
    )


def test_success_round_trip() -> None:
    original = response()
    assert original.success
    assert decode_response(encode_response(original)) == original


def test_error_round_trip() -> None:
    original = RenderResponse(
        request_id=42,
        error="OpenGL unavailable",
    )

    assert not original.success
    assert decode_response(encode_response(original)) == original


def test_unicode_error() -> None:
    original = RenderResponse(
        request_id=42,
        error="GPU error: \\u041e\\u0448\\u0438\\u0431\\u043a\\u0430",
    )

    assert decode_response(encode_response(original)) == original


def test_invalid_checksum() -> None:
    data = bytearray(encode_response(response()))
    data[-1] ^= 255

    with pytest.raises(ValueError, match="checksum"):
        decode_response(bytes(data))


def test_invalid_magic() -> None:
    data = encode_response(response())

    with pytest.raises(ValueError):
        decode_response(b"FAIL" + data[4:])


def test_invalid_version() -> None:
    data = bytearray(encode_response(response()))
    pack_into("<H", data, 4, 65535)

    with pytest.raises(ValueError):
        decode_response(bytes(data))


def test_invalid_status() -> None:
    data = bytearray(encode_response(response()))
    data[14] = 255

    with pytest.raises(ValueError):
        decode_response(bytes(data))


@pytest.mark.parametrize("length", [0, 1, 10, RESPONSE_HEADER.size - 1])
def test_truncated_header(length: int) -> None:
    with pytest.raises(ValueError):
        decode_response(encode_response(response())[:length])


def test_truncated_payload() -> None:
    with pytest.raises(ValueError):
        decode_response(encode_response(response())[:-1])


def test_trailing_payload() -> None:
    with pytest.raises(ValueError):
        decode_response(encode_response(response()) + b"extra")


def test_invalid_pixel_count() -> None:
    with pytest.raises(ValueError):
        replace(response(), pixels=b"")


def test_invalid_dimensions() -> None:
    with pytest.raises(ValueError):
        replace(response(), width=0)


def test_image_limit() -> None:
    with pytest.raises(ValueError):
        replace(response(), width=16384, height=16384)


def test_error_limit() -> None:
    with pytest.raises(ValueError):
        RenderResponse(request_id=42, error="x" * 4097)


def test_mixed_response() -> None:
    with pytest.raises(ValueError):
        replace(response(), error="Failure")


def test_invalid_request_id() -> None:
    with pytest.raises(ValueError):
        replace(response(), request_id=-1)


def test_full_hd_round_trip() -> None:
    original = RenderResponse(
        request_id=100,
        width=1920,
        height=1080,
        pixels=bytes(1920 * 1080 * 4),
    )

    assert decode_response(encode_response(original)) == original
