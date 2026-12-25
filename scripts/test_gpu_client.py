import subprocess
import sys
from time import perf_counter

from src.rendering.client import GpuClient
from src.rendering.protocol import RenderRequest


class HangingClient(GpuClient):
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

        return process


class CrashingClient(GpuClient):
    def _start(self) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(
            [sys.executable, "-c", "import os; os._exit(7)"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        self._process = process
        self.test_process = process

        return process


def request(request_id: int) -> RenderRequest:
    return RenderRequest(
        request_id=request_id,
        width=1280,
        height=720,
        pixel_ratio=1.0,
        points=((100.0, 100.0), (1100.0, 100.0)),
    )


def check_normal() -> None:
    client = GpuClient(timeout=5.0)
    process = None
    reference = None

    try:
        for index in range(10):
            tick = perf_counter()
            result = client.render(request(index + 1))
            elapsed = (perf_counter() - tick) * 1000

            assert result.success
            assert result.request_id == index + 1
            assert result.width == 1280
            assert result.height == 720
            assert any(result.pixels[3::4])

            current = client._process
            assert current is not None
            assert current.poll() is None

            if process is None:
                process = current
                reference = result.pixels
            else:
                assert current is process
                assert result.pixels == reference

            print(
                f"Request {index + 1:02d} | "
                f"PID: {current.pid} | "
                f"{elapsed:.2f} ms | PASS"
            )

        assert not client.failed
        print("Persistent process: PASS")
        print("Repeated image consistency: PASS")

    finally:
        client.close()
        client.close()

    assert process is not None
    assert process.poll() is not None

    assert process.stdin is not None
    assert process.stdout is not None
    assert process.stdin.closed
    assert process.stdout.closed

    print("Process and pipe cleanup: PASS")

    try:
        client.render(request(100))
    except RuntimeError as error:
        assert str(error) == "GPU client closed"
    else:
        raise AssertionError("Closed client accepted request")

    print("Closed client protection: PASS")


def check_timeout() -> None:
    client = HangingClient(timeout=0.5)
    tick = perf_counter()

    try:
        try:
            client.render(request(1))
        except TimeoutError:
            elapsed = perf_counter() - tick
            assert elapsed < 5.0
            print(f"Timeout recovery: {elapsed:.3f} s | PASS")
        else:
            raise AssertionError("Timeout not detected")

        assert client.failed
        assert client.test_process.poll() is not None

        try:
            client.render(request(2))
        except RuntimeError as error:
            assert str(error) == "GPU client disabled"
        else:
            raise AssertionError("Failed client accepted request")

        print("Failed client protection: PASS")

    finally:
        client.close()


def check_crash() -> None:
    client = CrashingClient(timeout=5.0)

    try:
        try:
            client.render(request(1))
        except (EOFError, OSError, RuntimeError):
            assert client.failed
            assert client.test_process.poll() is not None
            print("Unexpected worker exit: PASS")
        else:
            raise AssertionError("Worker crash not detected")

    finally:
        client.close()


def main() -> None:
    check_normal()
    check_timeout()
    check_crash()

    print("GPU client integration: PASS")


if __name__ == "__main__":
    main()
