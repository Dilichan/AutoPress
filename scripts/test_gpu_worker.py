import subprocess
import sys
from io import BytesIO
from time import perf_counter

from src.rendering.protocol import (
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    RenderRequest,
    decode_response,
    encode_request,
)
from src.rendering.transport import read_frame, write_frame


def execute(payload: bytes) -> tuple[int, bytes, bytes]:
    process = subprocess.Popen(
        [sys.executable, "-m", "src.rendering.worker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        output, errors = process.communicate(
            input=payload,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise RuntimeError("GPU worker timeout") from None

    return process.returncode, output, errors


def main() -> None:
    requests = [
        RenderRequest(
            request_id=1,
            width=1280,
            height=720,
            pixel_ratio=1.0,
            points=((100.0, 100.0), (1100.0, 100.0)),
        ),
        RenderRequest(
            request_id=2,
            width=1280,
            height=720,
            pixel_ratio=1.5,
            points=((100.0, 100.0), (1100.0, 100.0)),
        ),
        RenderRequest(
            request_id=3,
            width=1280,
            height=720,
            pixel_ratio=1.0,
            points=(),
        ),
        RenderRequest(
            request_id=4,
            width=2560,
            height=1440,
            pixel_ratio=1.0,
            points=tuple(
                (float(i % 2560), float(i % 1440))
                for i in range(100_000)
            ),
        ),
    ]

    stream = BytesIO()

    for request in requests:
        write_frame(
            stream,
            encode_request(request),
            MAX_REQUEST_BYTES,
        )

    tick = perf_counter()

    code, output, errors = execute(stream.getvalue())

    elapsed = (perf_counter() - tick) * 1000

    if code != 0:
        print(errors.decode("utf-8", errors="replace"))
        raise RuntimeError(f"Worker exit code: {code}")

    responses = BytesIO(output)

    for request in requests:
        frame = read_frame(responses, MAX_RESPONSE_BYTES)
        assert frame is not None

        result = decode_response(frame)

        assert result.success, result.error
        assert result.request_id == request.request_id
        assert result.width == request.physical_width
        assert result.height == request.physical_height

        alpha = result.pixels[3::4]
        visible = len(alpha) - alpha.count(0)

        assert bool(visible) == bool(request.points)

        print(
            f"Request {request.request_id} | "
            f"{result.width}x{result.height} | "
            f"Visible: {visible} | PASS"
        )

    assert read_frame(responses, MAX_RESPONSE_BYTES) is None

    print(f"Total exchange time: {elapsed:.2f} ms")
    print(f"Received: {len(output) / 1048576:.2f} MiB")
    print("Multiple requests: PASS")

    code, output, _ = execute(b"")
    assert code == 0
    assert output == b""
    print("Clean EOF: PASS")

    code, output, _ = execute(b"invalid")
    assert code == 2
    assert output == b""
    print("Invalid frame: PASS")

    stream = BytesIO()
    write_frame(stream, b"invalid", MAX_REQUEST_BYTES)

    code, output, _ = execute(stream.getvalue())
    assert code == 2
    assert output == b""
    print("Invalid request: PASS")

    process = subprocess.Popen(
        [sys.executable, "-m", "src.rendering.worker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        process.kill()
        process.communicate(timeout=5)
        assert process.poll() is not None
        assert process.returncode != 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)

    print("Forced termination: PASS")
    print("GPU worker integration: PASS")


if __name__ == "__main__":
    main()
