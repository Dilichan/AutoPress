import ctypes as C
from ctypes import wintypes as W
from dataclasses import dataclass

from src.backends.winapi import user32


class MonitorInfoEx(C.Structure):
    _fields_ = [
        ("cbSize", W.DWORD),
        ("rcMonitor", W.RECT),
        ("rcWork", W.RECT),
        ("dwFlags", W.DWORD),
        ("szDevice", W.WCHAR * 32),
    ]


MONITORINFOF_PRIMARY = 1

MonitorEnumProc = C.WINFUNCTYPE(
    W.BOOL,
    W.HANDLE,
    W.HDC,
    C.POINTER(W.RECT),
    W.LPARAM,
)

user32.EnumDisplayMonitors.argtypes = [
    W.HDC,
    C.POINTER(W.RECT),
    MonitorEnumProc,
    W.LPARAM,
]
user32.EnumDisplayMonitors.restype = W.BOOL

user32.GetMonitorInfoW.argtypes = [
    W.HANDLE,
    C.POINTER(MonitorInfoEx),
]
user32.GetMonitorInfoW.restype = W.BOOL


@dataclass(frozen=True, slots=True)
class NativeMonitor:
    name: str
    x: int
    y: int
    width: int
    height: int
    primary: bool


def enumerate_monitors() -> list[NativeMonitor]:
    monitors: list[NativeMonitor] = []
    errors: list[int] = []

    @MonitorEnumProc
    def callback(handle, dc, rect, data):
        info = MonitorInfoEx()
        info.cbSize = C.sizeof(MonitorInfoEx)

        if not user32.GetMonitorInfoW(handle, C.byref(info)):
            errors.append(C.get_last_error())
            return False

        area = info.rcMonitor

        monitors.append(
            NativeMonitor(
                name=info.szDevice,
                x=area.left,
                y=area.top,
                width=area.right - area.left,
                height=area.bottom - area.top,
                primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
            )
        )

        return True

    C.set_last_error(0)
    result = user32.EnumDisplayMonitors(None, None, callback, 0)

    if errors:
        raise OSError(errors[0], "GetMonitorInfoW failed")

    if not result:
        raise OSError(C.get_last_error(), "EnumDisplayMonitors failed")

    return monitors
