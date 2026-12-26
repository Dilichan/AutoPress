import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import perf_counter

import pytest

from src.rendering.secure_process import SecureProcess


def sleeping_process() -> SecureProcess:
    return SecureProcess(
        [
            sys.executable,
            "-c",
            "import time; time.sleep(60)",
        ]
    )


@pytest.mark.parametrize("iteration", range(10))
def test_concurrent_close(iteration: int) -> None:
    with sleeping_process() as process:
        barrier = Barrier(8)

        def close() -> None:
            barrier.wait(timeout=5)
            process.close()

        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(close) for _ in range(8)]

            for future in futures:
                future.result(timeout=10)

        assert process.poll() is not None
        assert process.stdin.closed
        assert process.stdout.closed


@pytest.mark.parametrize("operation", ["read", "write"])
@pytest.mark.parametrize("iteration", range(10))
def test_close_during_ipc(
    operation: str,
    iteration: int,
) -> None:
    with sleeping_process() as process:
        started = Event()
        payload = bytes(16 * 1024 * 1024)

        def exchange() -> None:
            started.set()

            try:
                if operation == "read":
                    assert process.stdout.read(4096) == b""
                else:
                    view = memoryview(payload)

                    while view:
                        written = process.stdin.write(view)

                        if not written:
                            break

                        view = view[written:]

            except (OSError, ValueError):
                pass

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(exchange)

            try:
                assert started.wait(5)

                tick = perf_counter()
                process.close()
                elapsed = perf_counter() - tick

                future.result(timeout=5)

                assert elapsed < 5
                assert process.poll() is not None
                assert process.stdin.closed
                assert process.stdout.closed

                print(f"{operation} #{iteration + 1}: {elapsed * 1000:.2f} ms | PASS")

            finally:
                process.close()
