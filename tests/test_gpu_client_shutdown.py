import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic

import pytest

from src.rendering.client import GpuClient
from src.rendering.process_job import ProcessJob
from src.rendering.protocol import RenderRequest, RenderResponse
from src.rendering.secure_process import SecureProcess


class BlockingClient(GpuClient):
    def __init__(self) -> None:
        super().__init__(timeout=30)
        self.exchange_started = Event()
        self.test_process: subprocess.Popen[bytes] | None = None

    def _start(self) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        self._process = process
        self.test_process = process

        try:
            self._job = ProcessJob()
            self._job.assign(process.pid)
        except Exception:
            self._terminate()
            raise

        return process

    def _exchange(
        self,
        process: subprocess.Popen[bytes] | SecureProcess,
        request: RenderRequest,
    ) -> RenderResponse:
        self.exchange_started.set()
        return super()._exchange(process, request)


def make_request(request_id: int = 1) -> RenderRequest:
    return RenderRequest(
        request_id=request_id,
        width=1280,
        height=720,
        pixel_ratio=1.0,
        points=((100.0, 100.0), (1100.0, 100.0)),
    )


def test_close_without_render() -> None:
    client = GpuClient()

    client.close()
    client.close()

    with pytest.raises(RuntimeError, match="GPU client closed"):
        client.render(make_request())


def test_close_interrupts_active_request() -> None:
    client = BlockingClient()

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(client.render, make_request())

        try:
            assert client.exchange_started.wait(5)

            started = monotonic()
            client.close()
            elapsed = monotonic() - started

            assert elapsed < 5

            with pytest.raises((EOFError, OSError, RuntimeError, ValueError)):
                future.result(timeout=5)

            process = client.test_process
            assert process is not None
            assert process.poll() is not None
            assert client._process is None
            assert client._job is None

            assert process.stdin is not None
            assert process.stdout is not None
            assert process.stdin.closed
            assert process.stdout.closed

        finally:
            client.close()


def test_close_rejects_queued_request() -> None:
    client = BlockingClient()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(client.render, make_request(1))

        try:
            assert client.exchange_started.wait(5)

            second = executor.submit(client.render, make_request(2))
            client.close()

            with pytest.raises((EOFError, OSError, RuntimeError, ValueError)):
                first.result(timeout=5)

            with pytest.raises(RuntimeError, match="GPU client closed"):
                second.result(timeout=5)

        finally:
            client.close()


def test_concurrent_close() -> None:
    client = BlockingClient()

    with ThreadPoolExecutor(max_workers=5) as executor:
        render = executor.submit(client.render, make_request())

        try:
            assert client.exchange_started.wait(5)

            closures = [executor.submit(client.close) for _ in range(4)]

            for future in closures:
                future.result(timeout=5)

            with pytest.raises((EOFError, OSError, RuntimeError, ValueError)):
                render.result(timeout=5)

            process = client.test_process
            assert process is not None
            assert process.poll() is not None

        finally:
            client.close()


@pytest.mark.parametrize("iteration", range(10))
def test_repeated_active_shutdown(iteration: int) -> None:
    client = BlockingClient()

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            client.render,
            make_request(iteration + 1),
        )

        try:
            assert client.exchange_started.wait(5)

            client.close()

            with pytest.raises((EOFError, OSError, RuntimeError, ValueError)):
                future.result(timeout=5)

            process = client.test_process
            assert process is not None
            assert process.poll() is not None
            assert client._job is None

        finally:
            client.close()
