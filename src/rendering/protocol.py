from dataclasses import dataclass
from math import isfinite
from struct import Struct
from typing import ClassVar
from zlib import crc32

PROTOCOL_VERSION = 1

MAX_POINTS = 1_000_000
MAX_DIMENSION = 16384
MAX_PIXELS = 33_554_432
MAX_COORDINATE = 16_777_216


@dataclass(frozen=True, slots=True)
class RenderRequest:
    request_id: int
    width: int
    height: int
    pixel_ratio: float
    points: tuple[tuple[float, float], ...]
    _point_limit: ClassVar[int | None] = MAX_POINTS

    def __post_init__(self) -> None:
        if not 0 <= self.request_id <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Invalid request ID")

        if not 1 <= self.width <= MAX_DIMENSION:
            raise ValueError("Invalid width")

        if not 1 <= self.height <= MAX_DIMENSION:
            raise ValueError("Invalid height")

        if not isfinite(self.pixel_ratio):
            raise ValueError("Invalid pixel ratio")

        if not 0.5 <= self.pixel_ratio <= 8.0:
            raise ValueError("Unsupported pixel ratio")

        if not 1 <= self.physical_width <= MAX_DIMENSION:
            raise ValueError("Invalid physical width")

        if not 1 <= self.physical_height <= MAX_DIMENSION:
            raise ValueError("Invalid physical height")

        if self.physical_width * self.physical_height > MAX_PIXELS:
            raise ValueError("Framebuffer too large")

        if self._point_limit is not None and len(self.points) > self._point_limit:
            raise ValueError("Too many points")

        for x, y in self.points:
            if not isfinite(x) or not isfinite(y):
                raise ValueError("Non-finite coordinate")

            if abs(x) > MAX_COORDINATE or abs(y) > MAX_COORDINATE:
                raise ValueError("Coordinate out of range")

    @property
    def physical_width(self) -> int:
        return round(self.width * self.pixel_ratio)

    @property
    def physical_height(self) -> int:
        return round(self.height * self.pixel_ratio)


@dataclass(frozen=True, slots=True)
class LocalRenderRequest(RenderRequest):
    _point_limit: ClassVar[int | None] = None


REQUEST_MAGIC = b"APRQ"
REQUEST_HEADER = Struct("<4sHQIIdI")
POINT_STRUCT = Struct("<dd")

MAX_REQUEST_BYTES = (
    REQUEST_HEADER.size + MAX_POINTS * POINT_STRUCT.size
)


def encode_request(request: RenderRequest) -> bytes:
    count = len(request.points)
    if count > MAX_POINTS:
        raise ValueError("Too many points")


    data = bytearray(
        REQUEST_HEADER.size + count * POINT_STRUCT.size
    )

    REQUEST_HEADER.pack_into(
        data,
        0,
        REQUEST_MAGIC,
        PROTOCOL_VERSION,
        request.request_id,
        request.width,
        request.height,
        request.pixel_ratio,
        count,
    )

    offset = REQUEST_HEADER.size

    for x, y in request.points:
        POINT_STRUCT.pack_into(data, offset, x, y)
        offset += POINT_STRUCT.size

    return bytes(data)


def decode_request(data: bytes) -> RenderRequest:
    if not REQUEST_HEADER.size <= len(data) <= MAX_REQUEST_BYTES:
        raise ValueError("Invalid request size")

    magic, version, request_id, width, height, ratio, count = (
        REQUEST_HEADER.unpack_from(data)
    )

    if magic != REQUEST_MAGIC:
        raise ValueError("Invalid request magic")

    if version != PROTOCOL_VERSION:
        raise ValueError("Unsupported protocol version")

    if count > MAX_POINTS:
        raise ValueError("Too many points")

    expected = REQUEST_HEADER.size + count * POINT_STRUCT.size

    if len(data) != expected:
        raise ValueError("Invalid payload size")

    points = tuple(
        POINT_STRUCT.iter_unpack(
            memoryview(data)[REQUEST_HEADER.size:]
        )
    )

    return RenderRequest(
        request_id=request_id,
        width=width,
        height=height,
        pixel_ratio=ratio,
        points=points,
    )


RESPONSE_MAGIC = b"APRS"
RESPONSE_HEADER = Struct("<4sHQBIIII")

MAX_IMAGE_BYTES = MAX_PIXELS * 4
MAX_ERROR_BYTES = 4096
MAX_RESPONSE_BYTES = RESPONSE_HEADER.size + MAX_IMAGE_BYTES


@dataclass(frozen=True, slots=True)
class RenderResponse:
    request_id: int
    width: int = 0
    height: int = 0
    pixels: bytes = b""
    error: str = ""

    def __post_init__(self) -> None:
        if not 0 <= self.request_id <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Invalid request ID")

        if self.error:
            if self.width or self.height or self.pixels:
                raise ValueError("Invalid error response")

            if len(self.error.encode("utf-8")) > MAX_ERROR_BYTES:
                raise ValueError("Error message too large")

            return

        if not 1 <= self.width <= MAX_DIMENSION:
            raise ValueError("Invalid width")

        if not 1 <= self.height <= MAX_DIMENSION:
            raise ValueError("Invalid height")

        if self.width * self.height > MAX_PIXELS:
            raise ValueError("Image too large")

        if len(self.pixels) != self.width * self.height * 4:
            raise ValueError("Invalid pixel payload")

    @property
    def success(self) -> bool:
        return not self.error


def encode_response(response: RenderResponse) -> bytes:
    payload = (
        response.pixels
        if response.success
        else response.error.encode("utf-8")
    )

    header = RESPONSE_HEADER.pack(
        RESPONSE_MAGIC,
        PROTOCOL_VERSION,
        response.request_id,
        int(not response.success),
        response.width,
        response.height,
        len(payload),
        crc32(payload),
    )

    return header + payload


def decode_response(data: bytes) -> RenderResponse:
    if not RESPONSE_HEADER.size <= len(data) <= MAX_RESPONSE_BYTES:
        raise ValueError("Invalid response size")

    (
        magic,
        version,
        request_id,
        status,
        width,
        height,
        length,
        checksum,
    ) = RESPONSE_HEADER.unpack_from(data)

    if magic != RESPONSE_MAGIC:
        raise ValueError("Invalid response magic")

    if version != PROTOCOL_VERSION:
        raise ValueError("Unsupported protocol version")

    if status not in (0, 1):
        raise ValueError("Invalid response status")

    if len(data) != RESPONSE_HEADER.size + length:
        raise ValueError("Invalid response payload size")

    if status == 1:
        if width or height or not 1 <= length <= MAX_ERROR_BYTES:
            raise ValueError("Invalid error payload")
    else:
        if not 1 <= width <= MAX_DIMENSION:
            raise ValueError("Invalid width")

        if not 1 <= height <= MAX_DIMENSION:
            raise ValueError("Invalid height")

        if width * height > MAX_PIXELS:
            raise ValueError("Image too large")

        if length != width * height * 4:
            raise ValueError("Invalid pixel payload")

    payload = data[RESPONSE_HEADER.size:]

    if crc32(payload) != checksum:
        raise ValueError("Response checksum mismatch")

    if status == 1:
        return RenderResponse(
            request_id=request_id,
            error=payload.decode("utf-8"),
        )

    return RenderResponse(
        request_id=request_id,
        width=width,
        height=height,
        pixels=payload,
    )
