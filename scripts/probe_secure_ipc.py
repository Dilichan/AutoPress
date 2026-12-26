import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

from scripts.probe_secure_launch import (
    HANDLE,
    HANDLE_LIST,
    JOB_LIST,
    LPVOID,
    SIZE_T,
    ProcessInformation,
    StartupInfoEx,
    delete,
    initialize,
    kernel,
    update,
)
from src.rendering.process_job import ProcessJob


def main() -> None:
    import msvcrt

    job = ProcessJob()
    descriptors: list[int] = []
    process = ProcessInformation()
    attributes = None
    initialized = False
    created = False

    try:
        child_read, parent_write = os.pipe()
        descriptors.extend((child_read, parent_write))

        parent_read, child_write = os.pipe()
        descriptors.extend((parent_read, child_write))

        stderr = os.open(os.devnull, os.O_WRONLY)
        descriptors.append(stderr)

        unrelated = os.open(os.devnull, os.O_RDONLY)
        descriptors.append(unrelated)

        inherited = (child_read, child_write, stderr)

        for fd in inherited:
            os.set_inheritable(fd, True)

        os.set_inheritable(unrelated, True)

        handles = (HANDLE * 3)(*(msvcrt.get_osfhandle(fd) for fd in inherited))

        jobs = (HANDLE * 1)(int(job._handle))

        size = SIZE_T()
        initialize(None, 2, 0, ctypes.byref(size))

        if not size.value:
            raise ctypes.WinError(ctypes.get_last_error())

        buffer = ctypes.create_string_buffer(size.value)
        attributes = ctypes.cast(buffer, LPVOID)

        if not initialize(attributes, 2, 0, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())

        initialized = True

        for attribute, values in (
            (JOB_LIST, jobs),
            (HANDLE_LIST, handles),
        ):
            if not update(
                attributes,
                0,
                attribute,
                ctypes.cast(values, LPVOID),
                ctypes.sizeof(values),
                None,
                None,
            ):
                raise ctypes.WinError(ctypes.get_last_error())

        startup = StartupInfoEx()
        startup.StartupInfo.cb = ctypes.sizeof(startup)
        startup.StartupInfo.dwFlags = 0x100
        startup.StartupInfo.hStdInput = handles[0]
        startup.StartupInfo.hStdOutput = handles[1]
        startup.StartupInfo.hStdError = handles[2]
        startup.lpAttributeList = attributes

        code = """
import ctypes
import sys

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.GetHandleInformation.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_ulong),
]
kernel.GetHandleInformation.restype = ctypes.c_int

flags = ctypes.c_ulong()
inherited = kernel.GetHandleInformation(
    int(sys.argv[1]),
    ctypes.byref(flags),
)

if inherited:
    sys.exit(9)

data = sys.stdin.buffer.read(16)
sys.stdout.buffer.write(data[::-1])
sys.stdout.buffer.flush()
"""

        command = ctypes.create_unicode_buffer(
            subprocess.list2cmdline(
                [
                    sys.executable,
                    "-c",
                    code,
                    str(msvcrt.get_osfhandle(unrelated)),
                ]
            )
        )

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

        if not create(
            sys.executable,
            command,
            None,
            None,
            True,
            0x00080000 | 0x08000000 | 4,
            None,
            None,
            ctypes.byref(startup),
            ctypes.byref(process),
        ):
            raise ctypes.WinError(ctypes.get_last_error())

        created = True

        for fd in inherited:
            os.close(fd)
            descriptors.remove(fd)

        resume = kernel.ResumeThread
        resume.argtypes = [HANDLE]
        resume.restype = wintypes.DWORD

        assert resume(process.hThread) == 1

        payload = b"0123456789ABCDEF"
        assert os.write(parent_write, payload) == len(payload)

        os.close(parent_write)
        descriptors.remove(parent_write)

        wait = kernel.WaitForSingleObject
        wait.argtypes = [HANDLE, wintypes.DWORD]
        wait.restype = wintypes.DWORD

        assert wait(process.hProcess, 5000) == 0

        exit_code = wintypes.DWORD()
        get_exit = kernel.GetExitCodeProcess
        get_exit.argtypes = [
            HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        get_exit.restype = wintypes.BOOL

        assert get_exit(process.hProcess, ctypes.byref(exit_code))
        assert exit_code.value == 0, exit_code.value

        response = os.read(parent_read, 4096)

        assert response == payload[::-1]
        assert os.read(parent_read, 1) == b""

        print("Restricted handle inheritance: PASS")
        print("Parent to child IPC: PASS")
        print("Child to parent IPC: PASS")
        print("Pipe EOF: PASS")
        print("Child exit code: PASS")
        print("Secure IPC prototype: PASS")

    finally:
        job.close()

        if created:
            wait = kernel.WaitForSingleObject
            wait.argtypes = [HANDLE, wintypes.DWORD]
            wait.restype = wintypes.DWORD
            wait(process.hProcess, 5000)

            close = kernel.CloseHandle
            close.argtypes = [HANDLE]
            close.restype = wintypes.BOOL

            close(process.hThread)
            close(process.hProcess)

        if initialized:
            delete(attributes)

        for fd in descriptors:
            os.close(fd)


if __name__ == "__main__":
    main()
