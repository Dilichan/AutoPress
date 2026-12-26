import ctypes
from collections.abc import Callable
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray


class DesktopEvents(QAbstractNativeEventFilter):
    def __init__(self, hwnd: int, changed: Callable[[bool], None]) -> None:
        super().__init__()
        self.hwnd, self.changed = hwnd, changed
        self.wts = ctypes.WinDLL("wtsapi32", use_last_error=True)
        self.wts.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
        self.wts.WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]
        self.registered = bool(self.wts.WTSRegisterSessionNotification(hwnd, 0))

    def nativeEventFilter(
        self, event_type: QByteArray | bytes | bytearray | memoryview, message: int,
    ) -> tuple[bool, int]:
        if event_type == b"windows_generic_MSG":
            event = wintypes.MSG.from_address(int(message))
            if event.message == 0x02B1 and event.wParam in (0x7, 0x8):
                self.changed(event.wParam == 0x7)
            elif event.message == 0x0218 and event.wParam in (4, 7, 18):
                self.changed(event.wParam == 4)
        return False, 0

    def close(self) -> None:
        if self.registered:
            self.wts.WTSUnRegisterSessionNotification(self.hwnd)
            self.registered = False
