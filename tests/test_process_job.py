import subprocess
import sys
from time import monotonic

import pytest
import win32api
import win32con
import win32event

from src.rendering.process_job import ProcessJob


def spawn_process() -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def cleanup(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.kill()

    process.wait(timeout=5)


def test_create_and_close() -> None:
    job = ProcessJob()
    job.close()
    job.close()


def test_close_terminates_process() -> None:
    job = ProcessJob()
    process = spawn_process()

    try:
        job.assign(process.pid)
        assert process.poll() is None

        started = monotonic()
        job.close()

        process.wait(timeout=5)

        assert process.poll() is not None
        assert monotonic() - started < 5
    finally:
        job.close()
        cleanup(process)


def test_close_terminates_multiple_processes() -> None:
    job = ProcessJob()
    processes: list[subprocess.Popen[bytes]] = []

    try:
        for _ in range(3):
            process = spawn_process()
            processes.append(process)
            job.assign(process.pid)

        assert all(p.poll() is None for p in processes)

        job.close()

        for process in processes:
            process.wait(timeout=5)
            assert process.poll() is not None
    finally:
        job.close()

        for process in processes:
            cleanup(process)


def test_unassigned_process_is_not_terminated() -> None:
    job = ProcessJob()
    assigned = spawn_process()
    unrelated = spawn_process()

    try:
        job.assign(assigned.pid)
        job.close()

        assigned.wait(timeout=5)

        assert assigned.poll() is not None
        assert unrelated.poll() is None
    finally:
        job.close()
        cleanup(assigned)
        cleanup(unrelated)


@pytest.mark.parametrize("pid", [0, -1, -100])
def test_invalid_pid(pid: int) -> None:
    job = ProcessJob()

    try:
        with pytest.raises(ValueError, match="Invalid process ID"):
            job.assign(pid)
    finally:
        job.close()


def test_closed_job_rejects_assignment() -> None:
    job = ProcessJob()
    process = spawn_process()

    try:
        job.close()

        with pytest.raises(RuntimeError, match="Process job closed"):
            job.assign(process.pid)

        assert process.poll() is None
    finally:
        cleanup(process)


def test_parent_termination_kills_child() -> None:
    code = """
import subprocess
import sys
import time

from src.rendering.process_job import ProcessJob

job = ProcessJob()

child = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(30)"],
    creationflags=subprocess.CREATE_NO_WINDOW,
)

try:
    job.assign(child.pid)
except Exception:
    child.kill()
    child.wait()
    raise

print(child.pid, flush=True)
time.sleep(30)
"""

    parent = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

    child_handle = None

    try:
        assert parent.stdout is not None
        line = parent.stdout.readline()
        assert line

        child_pid = int(line.strip())

        child_handle = win32api.OpenProcess(
            win32con.SYNCHRONIZE | win32con.PROCESS_TERMINATE,
            False,
            child_pid,
        )

        assert win32event.WaitForSingleObject(child_handle, 0) == win32event.WAIT_TIMEOUT

        parent.kill()
        parent.wait(timeout=5)

        assert win32event.WaitForSingleObject(child_handle, 5000) == win32event.WAIT_OBJECT_0

    finally:
        cleanup(parent)

        if parent.stdout is not None:
            parent.stdout.close()

        if child_handle is not None:
            try:
                if win32event.WaitForSingleObject(child_handle, 0) == win32event.WAIT_TIMEOUT:
                    win32api.TerminateProcess(child_handle, 1)
            finally:
                win32api.CloseHandle(child_handle)
