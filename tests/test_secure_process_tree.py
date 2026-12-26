import subprocess
import sys

import pytest
import win32api
import win32con
import win32event

from src.rendering.secure_process import SecureProcess

CHILD_CODE = """
import os
import subprocess
import sys
import time

child = subprocess.Popen([
    sys.executable,
    "-c",
    "import time; time.sleep(60)",
])

print(os.getpid(), child.pid, flush=True)
time.sleep(60)
"""


def open_process(pid: int):
    return win32api.OpenProcess(
        win32con.SYNCHRONIZE | win32con.PROCESS_TERMINATE,
        False,
        pid,
    )


def assert_running(handle) -> None:
    assert win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT


def assert_terminated(handle) -> None:
    assert win32event.WaitForSingleObject(handle, 5000) == win32event.WAIT_OBJECT_0


def cleanup_handle(handle) -> None:
    try:
        if win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT:
            win32api.TerminateProcess(handle, 1)
            win32event.WaitForSingleObject(handle, 5000)
    finally:
        win32api.CloseHandle(handle)


@pytest.mark.parametrize("iteration", range(5))
def test_close_terminates_tree(iteration: int) -> None:
    handles = []

    try:
        with SecureProcess([sys.executable, "-c", CHILD_CODE]) as process:
            line = process.stdout.readline()
            assert line

            child_pid, grandchild_pid = map(int, line.split())

            for pid in {process.pid, child_pid, grandchild_pid}:
                handles.append(open_process(pid))

            for handle in handles:
                assert_running(handle)

            process.close()

            for handle in handles:
                assert_terminated(handle)

            print(f"Tree shutdown {iteration + 1}: {len(handles)} processes terminated")

    finally:
        for handle in handles:
            cleanup_handle(handle)


@pytest.mark.parametrize("iteration", range(5))
def test_parent_crash_terminates_tree(iteration: int) -> None:
    parent_code = (
        "import sys, time\n"
        "from src.rendering.secure_process import SecureProcess\n"
        f"process = SecureProcess([sys.executable, '-c', {CHILD_CODE!r}])\n"
        "line = process.stdout.readline()\n"
        "print(process.pid, line.decode().strip(), flush=True)\n"
        "time.sleep(60)\n"
    )

    compile(parent_code, "<parent_test>", "exec")

    parent = subprocess.Popen(
        [sys.executable, "-c", parent_code],
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

    handles = []

    try:
        assert parent.stdout is not None

        line = parent.stdout.readline()
        assert line

        pids = set(map(int, line.split()))

        for pid in pids:
            handles.append(open_process(pid))

        for handle in handles:
            assert_running(handle)

        parent.kill()
        parent.wait(timeout=5)

        for handle in handles:
            assert_terminated(handle)

        print(f"Parent crash {iteration + 1}: {len(handles)} processes terminated")

    finally:
        if parent.poll() is None:
            parent.kill()

        parent.wait(timeout=5)

        if parent.stdout is not None:
            parent.stdout.close()

        for handle in handles:
            cleanup_handle(handle)
