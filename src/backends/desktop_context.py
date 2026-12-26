import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import PureWindowsPath

import pywintypes
import win32api
import win32gui
import win32process

from src.backends.winapi import user32


@dataclass(frozen=True, slots=True)
class Foreground:
    window: int
    pid: int
    created: int
    executable: str


class DesktopContext:
    def __init__(self) -> None:
        self.last_external: Foreground | None = None
        self.current: Foreground | None = None
        self.own_window = False
        user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        user32.OpenInputDesktop.restype = wintypes.HANDLE
        user32.CloseDesktop.argtypes = [wintypes.HANDLE]
        user32.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]

    def interactive(self) -> bool:
        desktop = user32.OpenInputDesktop(0, False, 1)
        if not desktop:
            return False
        try:
            name = ctypes.create_unicode_buffer(64)
            needed = wintypes.DWORD()
            return bool(user32.GetUserObjectInformationW(
                desktop, 2, name, ctypes.sizeof(name), ctypes.byref(needed),
            )) and name.value.casefold() == "default"
        finally:
            user32.CloseDesktop(desktop)

    def refresh(self) -> None:
        hwnd = win32gui.GetForegroundWindow()
        self.own_window = False
        try:
            pid = win32process.GetWindowThreadProcessId(hwnd)[1] if hwnd else 0
            self.own_window = pid == os.getpid()
            if not pid or self.own_window:
                self.current = None
                return
            if self.current is not None and (hwnd, pid) == (self.current.window, self.current.pid):
                return
            handle = win32api.OpenProcess(0x1000, False, pid)
            try:
                times = win32process.GetProcessTimes(handle)
                name = PureWindowsPath(win32process.GetModuleFileNameEx(handle, 0)).name
                created = int(times["CreationTime"].timestamp() * 1e6)
                self.current = Foreground(hwnd, pid, created, name)
            finally:
                win32api.CloseHandle(handle)
            self.last_external = self.current
        except (pywintypes.error, OSError):
            self.current = None

    def reset(self) -> None:
        self.current = self.last_external = None
