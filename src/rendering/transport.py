from struct import Struct
from typing import IO

FRAME_HEADER = Struct("<I")


def read_exact(
    stream: IO[bytes],
    size: int,
) -> bytes:
    if size < 0:
        raise ValueError("Invalid read size")

    data = bytearray()

    while len(data) < size:
        chunk = stream.read(size - len(data))

        if not chunk:
            raise EOFError("Unexpected end of stream")

        data.extend(chunk)

    return bytes(data)


def read_frame(
    stream: IO[bytes],
    max_size: int,
) -> bytes | None:
    if max_size <= 0:
        raise ValueError("Invalid frame limit")

    first = stream.read(1)

    if not first:
        return None

    header = first + read_exact(
        stream, FRAME_HEADER.size - 1
    )

    (size,) = FRAME_HEADER.unpack(header)

    if not 1 <= size <= max_size:
        raise ValueError("Invalid frame size")

    return read_exact(stream, size)


def write_all(
    stream: IO[bytes],
    data: bytes,
) -> None:
    view = memoryview(data)
    offset = 0

    while offset < len(view):
        written = stream.write(view[offset:])

        if written is None or written <= 0:
            raise OSError("Stream write failed")

        offset += written


def write_frame(
    stream: IO[bytes],
    data: bytes,
    max_size: int,
) -> None:
    if not 1 <= len(data) <= min(max_size, 0xFFFFFFFF):
        raise ValueError("Invalid frame size")

    write_all(stream, FRAME_HEADER.pack(len(data)))
    write_all(stream, data)

    stream.flush()
