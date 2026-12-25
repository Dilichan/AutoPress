import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from src.rendering.process_job import ProcessJob
from src.rendering.protocol import (
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    RenderRequest,
    RenderResponse,
    decode_response,
    encode_request,
)
from src.rendering.secure_process import SecureProcess
from src.rendering.transport import read_frame, write_frame


class GpuClient:
    def __init__(self, timeout: float = 5.0) -> None:
        if timeout <= 0:
            raise ValueError("Invalid timeout")

        self._timeout = timeout
        self._process: subprocess.Popen[bytes] | SecureProcess | None = None
        self._job: ProcessJob | None = None
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="gpu-transport",
        )
        self._lock = Lock()
        self._render_lock = Lock()
        self._closed = False
        self._failed = False

    @property
    def failed(self) -> bool:
        return self._failed

    def _start(self) -> subprocess.Popen[bytes] | SecureProcess:
        if getattr(sys, "frozen", False):
            command = [sys.executable, "--gpu-worker"]
        else:
            command = [
                sys.executable,
                "-m",
                "src.main",
                "--gpu-worker",
            ]

        process = SecureProcess(command)

        self._process = process
        return process

    def _exchange(
        self,
        process: subprocess.Popen[bytes] | SecureProcess,
        request: RenderRequest,
    ) -> RenderResponse:
        if process.stdin is None or process.stdout is None:
            raise RuntimeError("Worker pipes unavailable")

        write_frame(
            process.stdin,
            encode_request(request),
            MAX_REQUEST_BYTES,
        )

        frame = read_frame(
            process.stdout,
            MAX_RESPONSE_BYTES,
        )

        if frame is None:
            raise EOFError("GPU worker disconnected")

        response = decode_response(frame)

        if response.request_id != request.request_id:
            raise RuntimeError("Unexpected response ID")

        if not response.success:
            raise RuntimeError(response.error)

        if response.width != request.physical_width or response.height != request.physical_height:
            raise RuntimeError("Unexpected response dimensions")

        return response

    def render(self, request: RenderRequest) -> RenderResponse:
        with self._render_lock:
            with self._lock:
                if self._closed:
                    raise RuntimeError("GPU client closed")

                if self._failed:
                    raise RuntimeError("GPU client disabled")

                try:
                    process = self._process

                    if process is None:
                        process = self._start()

                    if process.poll() is not None:
                        raise RuntimeError("GPU worker exited")

                    future = self._executor.submit(
                        self._exchange,
                        process,
                        request,
                    )

                except Exception:
                    self._failed = True
                    self._terminate()
                    raise

            try:
                response = future.result(timeout=self._timeout)

            except Exception:
                with self._lock:
                    if not self._closed:
                        self._failed = True
                        self._terminate()

                raise

            with self._lock:
                if self._closed:
                    raise RuntimeError("GPU client closed")

                return response

    def _terminate(self) -> None:
        process = self._process
        self._process = None

        job = self._job
        self._job = None

        if job is not None:
            job.close()

        if process is None:
            return

        if isinstance(process, SecureProcess):
            process.close()
            return

        if process.poll() is None:
            process.kill()

        process.wait(timeout=5)

        if process.stdin is not None:
            process.stdin.close()

        if process.stdout is not None:
            process.stdout.close()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return

            self._closed = True

            try:
                self._terminate()
            finally:
                self._executor.shutdown(
                    wait=False,
                    cancel_futures=True,
                )
