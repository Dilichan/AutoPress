import ctypes
import math
import msvcrt
import os
import subprocess
from contextlib import ExitStack
from ctypes import wintypes
from pathlib import Path
from threading import Lock
from typing import BinaryIO

from src.rendering.process_job import ProcessJob

kernel = ctypes.WinDLL("kernel32", use_last_error=True)

SIZE_T = ctypes.c_size_t
HANDLE = wintypes.HANDLE
LPVOID = ctypes.c_void_p

JOB_LIST = 0x0002000D
HANDLE_LIST = 0x00020002

initialize = kernel.InitializeProcThreadAttributeList
initialize.argtypes = [
    LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.POINTER(SIZE_T),
]
initialize.restype = wintypes.BOOL

update = kernel.UpdateProcThreadAttribute
update.argtypes = [
    LPVOID,
    wintypes.DWORD,
    SIZE_T,
    LPVOID,
    SIZE_T,
    LPVOID,
    ctypes.POINTER(SIZE_T),
]
update.restype = wintypes.BOOL

delete = kernel.DeleteProcThreadAttributeList
delete.argtypes = [LPVOID]
delete.restype = None


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", LPVOID),
        ("hStdInput", HANDLE),
        ("hStdOutput", HANDLE),
        ("hStdError", HANDLE),
    ]


class StartupInfoEx(ctypes.Structure):
    _fields_ = [
        ("StartupInfo", StartupInfo),
        ("lpAttributeList", LPVOID),
    ]


class ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", HANDLE),
        ("hThread", HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
STARTF_USESTDHANDLES = 0x00000100

WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
INFINITE = 0xFFFFFFFF

create = kernel.CreateProcessW
create.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPWSTR,
    LPVOID,
    LPVOID,
    wintypes.BOOL,
    wintypes.DWORD,
    LPVOID,
    wintypes.LPCWSTR,
    ctypes.POINTER(StartupInfoEx),
    ctypes.POINTER(ProcessInformation),
]
create.restype = wintypes.BOOL

resume = kernel.ResumeThread
resume.argtypes = [HANDLE]
resume.restype = wintypes.DWORD

wait = kernel.WaitForSingleObject
wait.argtypes = [HANDLE, wintypes.DWORD]
wait.restype = wintypes.DWORD

get_exit = kernel.GetExitCodeProcess
get_exit.argtypes = [
    HANDLE,
    ctypes.POINTER(wintypes.DWORD),
]
get_exit.restype = wintypes.BOOL

close_handle = kernel.CloseHandle
close_handle.argtypes = [HANDLE]
close_handle.restype = wintypes.BOOL

in_job = kernel.IsProcessInJob
in_job.argtypes = [
    HANDLE,
    HANDLE,
    ctypes.POINTER(wintypes.BOOL),
]
in_job.restype = wintypes.BOOL


def check(result: int) -> None:
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())


class SecureProcess:
    def __init__(
        self,
        args: list[str],
        cwd: str | None = None,
    ) -> None:
        if not args or not Path(args[0]).is_absolute():
            raise ValueError("Absolute executable path required")

        self.args = tuple(args)
        self.returncode: int | None = None
        self._closed = False
        self._close_lock = Lock()

        self.stdin: BinaryIO
        self.stdout: BinaryIO

        process = ProcessInformation()

        with ExitStack() as resources, ExitStack() as temporary, ExitStack() as parent_descriptors:
            job = ProcessJob()
            resources.callback(job.close)

            child_read, parent_write = os.pipe()
            temporary.callback(os.close, child_read)
            parent_descriptors.callback(os.close, parent_write)

            parent_read, child_write = os.pipe()
            temporary.callback(os.close, child_write)
            parent_descriptors.callback(os.close, parent_read)

            stderr = os.open(os.devnull, os.O_WRONLY)
            temporary.callback(os.close, stderr)

            inherited = (child_read, child_write, stderr)

            for fd in inherited:
                os.set_inheritable(fd, True)

            handles = (HANDLE * 3)(*(msvcrt.get_osfhandle(fd) for fd in inherited))

            jobs = (HANDLE * 1)(int(job._handle))

            size = SIZE_T()
            initialize(None, 2, 0, ctypes.byref(size))

            if not size.value:
                raise ctypes.WinError(ctypes.get_last_error())

            buffer = ctypes.create_string_buffer(size.value)
            attributes = ctypes.cast(buffer, LPVOID)

            check(initialize(attributes, 2, 0, ctypes.byref(size)))

            temporary.callback(delete, attributes)

            for attribute, values in (
                (JOB_LIST, jobs),
                (HANDLE_LIST, handles),
            ):
                check(
                    update(
                        attributes,
                        0,
                        attribute,
                        ctypes.cast(values, LPVOID),
                        ctypes.sizeof(values),
                        None,
                        None,
                    )
                )

            startup = StartupInfoEx()
            startup.StartupInfo.cb = ctypes.sizeof(startup)
            startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES
            startup.StartupInfo.hStdInput = handles[0]
            startup.StartupInfo.hStdOutput = handles[1]
            startup.StartupInfo.hStdError = handles[2]
            startup.lpAttributeList = attributes

            command = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))

            check(
                create(
                    args[0],
                    command,
                    None,
                    None,
                    True,
                    CREATE_SUSPENDED | CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT,
                    None,
                    cwd,
                    ctypes.byref(startup),
                    ctypes.byref(process),
                )
            )

            resources.callback(close_handle, process.hProcess)
            temporary.callback(close_handle, process.hThread)

            assigned = wintypes.BOOL()

            check(
                in_job(
                    process.hProcess,
                    int(job._handle),
                    ctypes.byref(assigned),
                )
            )

            if not assigned.value:
                raise RuntimeError("Worker job assignment missing")

            # Duplicate parent descriptors so that each owner
            # has an independent descriptor lifetime.
            self.stdin = os.fdopen(
                os.dup(parent_write),
                "wb",
                buffering=0,
            )
            resources.callback(self.stdin.close)

            self.stdout = os.fdopen(
                os.dup(parent_read),
                "rb",
                buffering=0,
            )
            resources.callback(self.stdout.close)

            # Original parent descriptors are closed before returning.
            self.pid = int(process.dwProcessId)
            self._handle = process.hProcess
            self._job = job

            previous = resume(process.hThread)

            if previous == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())

            if previous != 1:
                raise RuntimeError("Unexpected worker suspend count")

            self._resources = resources.pop_all()

    def poll(self) -> int | None:
        if self.returncode is not None:
            return self.returncode

        if self._closed:
            raise RuntimeError("Process closed")

        result = wait(self._handle, 0)

        if result == WAIT_TIMEOUT:
            return None

        if result != WAIT_OBJECT_0:
            raise ctypes.WinError(ctypes.get_last_error())

        code = wintypes.DWORD()
        check(get_exit(self._handle, ctypes.byref(code)))

        self.returncode = int(code.value)
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is not None:
            return self.returncode

        if self._closed:
            raise RuntimeError("Process closed")

        milliseconds = INFINITE

        if timeout is not None:
            if not math.isfinite(timeout) or timeout < 0:
                raise ValueError("Invalid process timeout")

            milliseconds = min(
                math.ceil(timeout * 1000),
                INFINITE - 1,
            )

        result = wait(self._handle, milliseconds)

        if result == WAIT_TIMEOUT:
            if timeout is None:
                raise RuntimeError("Unexpected infinite wait timeout")

            raise subprocess.TimeoutExpired(self.args, timeout)

        if result != WAIT_OBJECT_0:
            raise ctypes.WinError(ctypes.get_last_error())

        code = self.poll()

        if code is None:
            raise RuntimeError("Process exit state unavailable")

        return code

    def kill(self) -> None:
        self._job.close()

    def close(self) -> None:
        with self._close_lock:
            if self._closed:
                return

            try:
                self.kill()
                self.wait(timeout=5)
            finally:
                self._closed = True
                self._resources.close()

    def __enter__(self) -> "SecureProcess":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
