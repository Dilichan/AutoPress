import ctypes
import gc
import sys
from ctypes import wintypes
from pathlib import Path

import pytest

from src.rendering.secure_process import SecureProcess

kernel = ctypes.WinDLL("kernel32", use_last_error=True)

current_process = kernel.GetCurrentProcess
current_process.argtypes = []
current_process.restype = wintypes.HANDLE

get_handle_count = kernel.GetProcessHandleCount
get_handle_count.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.DWORD),
]
get_handle_count.restype = wintypes.BOOL


def handle_count() -> int:
    count = wintypes.DWORD()

    if not get_handle_count(
        current_process(),
        ctypes.byref(count),
    ):
        raise ctypes.WinError(ctypes.get_last_error())

    return int(count.value)


def normal_launch() -> None:
    with SecureProcess([sys.executable, "-c", "pass"]) as process:
        assert process.wait(timeout=5) == 0


def forced_shutdown() -> None:
    with SecureProcess([sys.executable, "-c", "import time; time.sleep(60)"]) as process:
        assert process.poll() is None
        process.kill()
        process.wait(timeout=5)


@pytest.mark.parametrize(
    "operation",
    [normal_launch, forced_shutdown],
)
def test_repeated_process_cleanup(operation) -> None:
    for _ in range(5):
        operation()

    gc.collect()
    before = handle_count()

    for _ in range(100):
        operation()

    gc.collect()
    after = handle_count()

    print(f"{operation.__name__}: before={before}, after={after}, delta={after - before:+d}")

    assert after <= before


def test_missing_executable(tmp_path: Path) -> None:
    executable = str(tmp_path / "missing.exe")

    with pytest.raises(OSError):
        SecureProcess([executable])


def test_invalid_working_directory(tmp_path: Path) -> None:
    directory = str(tmp_path / "missing-directory")

    with pytest.raises(OSError):
        SecureProcess(
            [sys.executable, "-c", "pass"],
            cwd=directory,
        )


@pytest.mark.parametrize("failure", ["executable", "directory"])
def test_failed_launch_cleanup(
    tmp_path: Path,
    failure: str,
) -> None:
    def operation() -> None:
        with pytest.raises(OSError):
            if failure == "executable":
                SecureProcess([str(tmp_path / "missing.exe")])
            else:
                SecureProcess(
                    [sys.executable, "-c", "pass"],
                    cwd=str(tmp_path / "missing-directory"),
                )

    for _ in range(5):
        operation()

    gc.collect()
    before = handle_count()

    for _ in range(100):
        operation()

    gc.collect()
    after = handle_count()

    print(f"Failed launch ({failure}): before={before}, after={after}, delta={after - before:+d}")

    assert after <= before
