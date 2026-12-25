import ctypes as C
from ctypes import wintypes as W

from src.backends.winapi import kernel32

CREATE_WAITABLE_TIMER_HIGH_RESOLUTION = 0x00000002
TIMER_ACCESS = 0x00100002
WAIT_OBJECT_0 = 0
INFINITE = 0xFFFFFFFF

create_timer = kernel32.CreateWaitableTimerExW
create_timer.argtypes = [
    C.c_void_p,
    W.LPCWSTR,
    W.DWORD,
    W.DWORD,
]
create_timer.restype = W.HANDLE

set_timer = kernel32.SetWaitableTimer
set_timer.argtypes = [
    W.HANDLE,
    C.POINTER(C.c_longlong),
    W.LONG,
    C.c_void_p,
    C.c_void_p,
    W.BOOL,
]
set_timer.restype = W.BOOL

wait_timer = kernel32.WaitForSingleObject
wait_timer.argtypes = [W.HANDLE, W.DWORD]
wait_timer.restype = W.DWORD

close_handle = kernel32.CloseHandle
close_handle.argtypes = [W.HANDLE]
close_handle.restype = W.BOOL


class HighResolutionTimer:
    def __init__(self) -> None:
        self._handle = create_timer(
            None,
            None,
            CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,
            TIMER_ACCESS,
        )

        if not self._handle:
            raise C.WinError(C.get_last_error())

    def wait_ns(self, duration_ns: int) -> None:
        if not self._handle:
            raise RuntimeError("Timer is closed")

        if duration_ns <= 0:
            return

        due = C.c_longlong(
            -max(1, (duration_ns + 99) // 100)
        )

        if not set_timer(
            self._handle,
            C.byref(due),
            0,
            None,
            None,
            False,
        ):
            raise C.WinError(C.get_last_error())

        result = wait_timer(self._handle, INFINITE)

        if result != WAIT_OBJECT_0:
            raise C.WinError(C.get_last_error())

    def close(self) -> None:
        if self._handle:
            if not close_handle(self._handle):
                raise C.WinError(C.get_last_error())

            self._handle = None

create_event = kernel32.CreateEventW
create_event.argtypes = [
    C.c_void_p,
    W.BOOL,
    W.BOOL,
    W.LPCWSTR,
]
create_event.restype = W.HANDLE

set_event = kernel32.SetEvent
set_event.argtypes = [W.HANDLE]
set_event.restype = W.BOOL

wait_multiple = kernel32.WaitForMultipleObjects
wait_multiple.argtypes = [
    W.DWORD,
    C.POINTER(W.HANDLE),
    W.BOOL,
    W.DWORD,
]
wait_multiple.restype = W.DWORD


class InterruptibleTimer(HighResolutionTimer):
    def __init__(self) -> None:
        super().__init__()
        self._cancel = create_event(None, True, False, None)

        if not self._cancel:
            error = C.get_last_error()
            super().close()
            raise C.WinError(error)

        self._handles = (W.HANDLE * 2)(
            self._cancel, self._handle
        )

    def cancel(self) -> None:
        if not self._cancel:
            raise RuntimeError("Cancellation handle is closed")

        if not set_event(self._cancel):
            raise C.WinError(C.get_last_error())

    def wait_interruptible(self, duration_ns: int) -> bool:
        if not self._handle or not self._cancel:
            raise RuntimeError("Timer is closed")

        if duration_ns <= 0:
            result = wait_timer(self._cancel, 0)

            if result == WAIT_OBJECT_0:
                return True

            if result == 258:
                return False

            raise C.WinError(C.get_last_error())

        due = C.c_longlong(
            -max(1, (duration_ns + 99) // 100)
        )

        if not set_timer(
            self._handle, C.byref(due),
            0, None, None, False
        ):
            raise C.WinError(C.get_last_error())

        result = wait_multiple(
            2, self._handles, False, INFINITE
        )

        if result == WAIT_OBJECT_0:
            return True

        if result == WAIT_OBJECT_0 + 1:
            return False

        raise C.WinError(C.get_last_error())

    def close(self) -> None:
        try:
            if self._cancel:
                if not close_handle(self._cancel):
                    raise C.WinError(C.get_last_error())

                self._cancel = None
        finally:
            super().close()
