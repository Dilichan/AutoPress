import ctypes
import msvcrt
import os
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes
from typing import Any, BinaryIO

import win32api
import win32con

kernel = ctypes.WinDLL("kernel32", use_last_error=True)

get_std_handle = kernel.GetStdHandle
get_std_handle.argtypes = [wintypes.DWORD]
get_std_handle.restype = wintypes.HANDLE

get_file_type = kernel.GetFileType
get_file_type.argtypes = [wintypes.HANDLE]
get_file_type.restype = wintypes.DWORD

FILE_TYPE_PIPE = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


@contextmanager
def open_pipe(
    identifier: int,
    writable: bool,
) -> Iterator[BinaryIO]:
    handle = get_std_handle(identifier & 0xFFFFFFFF)

    if handle in (None, 0, INVALID_HANDLE_VALUE):
        raise OSError("Standard pipe unavailable")

    if get_file_type(handle) != FILE_TYPE_PIPE:
        raise OSError("Standard handle is not a pipe")

    process = win32api.GetCurrentProcess()

    duplicate: Any = win32api.DuplicateHandle(
        process,
        handle,
        process,
        0,
        False,
        win32con.DUPLICATE_SAME_ACCESS,
    )

    flags = os.O_BINARY | (os.O_WRONLY if writable else os.O_RDONLY)

    raw = duplicate.Detach()

    try:
        fd = msvcrt.open_osfhandle(raw, flags)
    except BaseException:
        win32api.CloseHandle(raw)
        raise

    try:
        stream = os.fdopen(
            fd,
            "wb" if writable else "rb",
            buffering=0,
        )
    except BaseException:
        os.close(fd)
        raise

    with stream:
        yield stream


@contextmanager
def worker_streams() -> Iterator[tuple[BinaryIO, BinaryIO]]:
    with open_pipe(-10, False) as input_stream:
        with open_pipe(-11, True) as output_stream:
            yield input_stream, output_stream
