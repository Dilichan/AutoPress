import ctypes
import subprocess
import sys
from collections.abc import Callable
from ctypes import wintypes
from typing import Any, cast

import win32api
import win32job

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


def check_atomic_launch(attributes, job) -> None:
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

    wait = kernel.WaitForSingleObject
    wait.argtypes = [HANDLE, wintypes.DWORD]
    wait.restype = wintypes.DWORD

    terminate = kernel.TerminateProcess
    terminate.argtypes = [HANDLE, wintypes.UINT]
    terminate.restype = wintypes.BOOL

    resume = kernel.ResumeThread
    resume.argtypes = [HANDLE]
    resume.restype = wintypes.DWORD

    in_job = kernel.IsProcessInJob
    in_job.argtypes = [
        HANDLE,
        HANDLE,
        ctypes.POINTER(wintypes.BOOL),
    ]
    in_job.restype = wintypes.BOOL

    startup = StartupInfoEx()
    startup.StartupInfo.cb = ctypes.sizeof(startup)
    startup.lpAttributeList = attributes

    process = ProcessInformation()

    command = ctypes.create_unicode_buffer(
        subprocess.list2cmdline(
            [
                sys.executable,
                "-c",
                "import time; time.sleep(60)",
            ]
        )
    )

    flags = 0x00080000 | 0x08000000 | 0x00000004

    if not create(
        sys.executable,
        command,
        None,
        None,
        True,
        flags,
        None,
        None,
        ctypes.byref(startup),
        ctypes.byref(process),
    ):
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        assigned = wintypes.BOOL()

        if not in_job(
            process.hProcess,
            int(job),
            ctypes.byref(assigned),
        ):
            raise ctypes.WinError(ctypes.get_last_error())

        assert assigned.value
        assert wait(process.hProcess, 0) == 258

        print(f"Created suspended PID: {process.dwProcessId}")
        print("Atomic job assignment before resume: PASS")

        assert resume(process.hThread) == 1
        assert wait(process.hProcess, 0) == 258

        print("ResumeThread: PASS")

        job.Close()

        assert wait(process.hProcess, 5000) == 0

        print("Kill on job close: PASS")
        print("Atomic process launch: PASS")

    finally:
        if wait(process.hProcess, 0) == 258:
            terminate(process.hProcess, 1)
            wait(process.hProcess, 5000)

        win32api.CloseHandle(process.hThread)
        win32api.CloseHandle(process.hProcess)


def main() -> None:
    size = SIZE_T()

    initialize(None, 2, 0, ctypes.byref(size))

    if not size.value:
        raise ctypes.WinError(ctypes.get_last_error())

    buffer = ctypes.create_string_buffer(size.value)
    attributes = ctypes.cast(buffer, LPVOID)

    if not initialize(attributes, 2, 0, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())

    job = None
    event = None

    try:
        create_job = cast(Callable[..., Any], win32job.CreateJobObject)
        job = create_job(None, "")

        limits = win32job.QueryInformationJobObject(
            job,
            win32job.JobObjectExtendedLimitInformation,
        )

        limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

        win32job.SetInformationJobObject(
            job,
            win32job.JobObjectExtendedLimitInformation,
            limits,
        )

        jobs = (HANDLE * 1)(int(job))

        if not update(
            attributes,
            0,
            JOB_LIST,
            ctypes.cast(jobs, LPVOID),
            ctypes.sizeof(jobs),
            None,
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())

        print("JOB_LIST: PASS")

        create_event = kernel.CreateEventW
        create_event.argtypes = [
            LPVOID,
            wintypes.BOOL,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        create_event.restype = HANDLE

        event = create_event(None, False, False, None)

        if not event:
            raise ctypes.WinError(ctypes.get_last_error())

        set_handle = kernel.SetHandleInformation
        set_handle.argtypes = [
            HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        set_handle.restype = wintypes.BOOL

        if not set_handle(event, 1, 1):
            raise ctypes.WinError(ctypes.get_last_error())

        handles = (HANDLE * 1)(event)

        if not update(
            attributes,
            0,
            HANDLE_LIST,
            ctypes.cast(handles, LPVOID),
            ctypes.sizeof(handles),
            None,
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())

        print("HANDLE_LIST: PASS")
        print(f"Attribute list size: {size.value} bytes")
        print("Combined attributes: PASS")

        check_atomic_launch(attributes, job)
        job = None

    finally:
        delete(attributes)

        if event:
            win32api.CloseHandle(event)

        if job is not None:
            job.Close()


if __name__ == "__main__":
    main()
