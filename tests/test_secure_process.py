import hashlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

import pytest

from src.rendering.secure_process import SecureProcess

ECHO_CODE = """
import sys

while True:
    data = sys.stdin.buffer.read(65536)

    if not data:
        break

    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
"""


@pytest.mark.parametrize(
    "size",
    [0, 16, 4096, 65536, 1048576, 16777216, 67108864, 134217728],
)
def test_binary_transfer(size: int) -> None:
    block = bytes(range(256)) * 4096
    expected = hashlib.sha256()

    with SecureProcess([sys.executable, "-c", ECHO_CODE]) as process:

        def send() -> None:
            remaining = size

            try:
                while remaining:
                    data = block[: min(remaining, len(block))]
                    view = memoryview(data)

                    while view:
                        written = process.stdin.write(view)

                        if not written:
                            raise RuntimeError("Incomplete write")

                        view = view[written:]

                    expected.update(data)
                    remaining -= len(data)

            finally:
                process.stdin.close()

        def receive() -> tuple[int, str]:
            received = 0
            digest = hashlib.sha256()

            while True:
                data = process.stdout.read(65536)

                if not data:
                    break

                received += len(data)
                digest.update(data)

            return received, digest.hexdigest()

        started = perf_counter()
        executor = ThreadPoolExecutor(max_workers=2)

        try:
            writer = executor.submit(send)
            reader = executor.submit(receive)

            writer.result(timeout=60)
            received, digest = reader.result(timeout=60)

            assert process.wait(timeout=5) == 0
            assert received == size
            assert digest == expected.hexdigest()

        finally:
            try:
                process.kill()
            finally:
                executor.shutdown(wait=True)

        elapsed = perf_counter() - started
        speed = size / 1048576 / max(elapsed, 0.000001)

        print(
            f"{size / 1048576:.3f} MiB | {elapsed * 1000:.2f} ms | {speed:.2f} MiB/s | SHA256 PASS"
        )

    assert process.stdin.closed
    assert process.stdout.closed


def test_exit_code() -> None:
    with SecureProcess([sys.executable, "-c", "raise SystemExit(17)"]) as process:
        assert process.wait(timeout=5) == 17
        assert process.poll() == 17


def test_wait_timeout() -> None:
    with SecureProcess([sys.executable, "-c", "import time; time.sleep(60)"]) as process:
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=0.05)

        assert process.poll() is None

        process.kill()
        process.wait(timeout=5)

        assert process.poll() is not None


def test_repeated_close() -> None:
    process = SecureProcess([sys.executable, "-c", "import time; time.sleep(60)"])

    process.close()
    process.close()
    process.close()

    assert process.poll() is not None
    assert process.stdin.closed
    assert process.stdout.closed


@pytest.mark.parametrize("args", [[], ["python.exe"]])
def test_invalid_executable(args: list[str]) -> None:
    with pytest.raises(ValueError):
        SecureProcess(args)
