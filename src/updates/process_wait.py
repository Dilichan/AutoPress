from contextlib import contextmanager

import win32api
import win32con
import win32event


@contextmanager
def open_process_for_wait(pid: int):
    if pid <= 0:
        raise ValueError("Invalid process identifier")

    handle = win32api.OpenProcess(
        win32con.SYNCHRONIZE | 0x1000,
        False,
        pid,
    )

    try:
        yield handle
    finally:
        win32api.CloseHandle(handle)


def wait_for_process_exit(
    handle,
    timeout_ms: int = 60000,
) -> bool:
    if not 0 <= timeout_ms <= 300000:
        raise ValueError("Invalid process timeout")

    result = win32event.WaitForSingleObject(
        handle,
        timeout_ms,
    )

    if result == win32event.WAIT_OBJECT_0:
        return True

    if result == win32event.WAIT_TIMEOUT:
        return False

    raise OSError(f"Unexpected process wait result: {result}")
