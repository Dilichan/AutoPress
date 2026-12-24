from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, QTimer

from src.backends import winapi as api


class EmergencyMonitor(QObject):
    def __init__(self, callback: Callable[[], None]) -> None:
        super().__init__()

        self._callback = callback
        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._check)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _check(self) -> None:
        if api.user32.GetAsyncKeyState(api.VK_F12) & 0x8000:
            self.stop()
            self._callback()
