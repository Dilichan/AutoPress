from pathlib import Path
from time import monotonic, sleep

import pywintypes
import win32con
import win32file


def wait_for_executable_release(
    path: Path,
    timeout: float = 60.0,
) -> bool:
    if not 0 < timeout <= 300:
        raise ValueError("Invalid executable release timeout")

    deadline = monotonic() + timeout

    while True:
        try:
            handle = win32file.CreateFile(
                str(path),
                win32con.DELETE,
                0,
                None,
                win32con.OPEN_EXISTING,
                0x00200000,
                None,
            )
        except pywintypes.error as error:
            if error.winerror not in (32, 33):
                raise

            remaining = deadline - monotonic()

            if remaining <= 0:
                return False

            sleep(min(0.2, remaining))
        else:
            handle.Close()
            return True

