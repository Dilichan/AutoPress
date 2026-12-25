import ctypes
import os
from ctypes import wintypes
from pathlib import Path

from src.updates.security import UpdateSecurityError


def validate_parent_process(handle: int, expected_path: Path) -> None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    query = kernel32.QueryFullProcessImageNameW
    query.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    query.restype = wintypes.BOOL

    buffer = ctypes.create_unicode_buffer(32768)
    size = wintypes.DWORD(len(buffer))

    if not query(int(handle), 0, buffer, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())

    actual = os.path.normcase(os.path.normpath(buffer.value))
    expected = os.path.normcase(os.path.normpath(str(expected_path)))

    if actual != expected:
        raise UpdateSecurityError("Unexpected parent executable path")
