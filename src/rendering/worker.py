from typing import BinaryIO

from PySide6.QtGui import QGuiApplication

from src.rendering.gpu_renderer import GpuRenderer
from src.rendering.protocol import (
    MAX_ERROR_BYTES,
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    RenderResponse,
    decode_request,
    encode_response,
)
from src.rendering.transport import read_frame, write_frame


def error_message(error: Exception) -> str:
    message = f"{type(error).__name__}: {error}"

    return message.encode("utf-8", errors="replace")[:MAX_ERROR_BYTES].decode(
        "utf-8", errors="ignore"
    )


def serve(
    input_stream: BinaryIO,
    output_stream: BinaryIO,
) -> int:
    renderer: GpuRenderer | None = None

    try:
        while True:
            frame = read_frame(
                input_stream,
                MAX_REQUEST_BYTES,
            )

            if frame is None:
                return 0

            request = decode_request(frame)
            del frame

            failed = False

            try:
                if renderer is None:
                    renderer = GpuRenderer()

                response = renderer.render(request)

            except Exception as error:
                failed = True

                response = RenderResponse(
                    request_id=request.request_id,
                    error=error_message(error),
                )

            write_frame(
                output_stream,
                encode_response(response),
                MAX_RESPONSE_BYTES,
            )

            del response
            del request

            if failed:
                return 2

    finally:
        if renderer is not None:
            renderer.close()


def main() -> int:
    from src.rendering.worker_stdio import worker_streams

    try:
        with worker_streams() as (input_stream, output_stream):
            app = QGuiApplication(["AutoPress GPU Worker"])

            try:
                return serve(input_stream, output_stream)
            finally:
                app.quit()

    except (EOFError, OSError, ValueError):
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
