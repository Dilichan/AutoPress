from collections.abc import Callable
from threading import Event, Thread

from PySide6.QtCore import QObject, Qt, Signal

from src.backends import winapi as api


class EmergencyMonitor(QObject):
    triggered = Signal()

    def __init__(
        self,
        callback: Callable[[], None],
        cancel_playback: Callable[[], None],
    ) -> None:
        super().__init__()

        self._cancel_playback = cancel_playback
        self._stop = Event()
        self._thread: Thread | None = None

        self.triggered.connect(
            callback,
            Qt.ConnectionType.QueuedConnection,
        )

    def start(self) -> None:
        self.stop()
        self._stop.clear()

        self._thread = Thread(
            target=self._run,
            name="EmergencyMonitor",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

        if self._thread is not None:
            self._thread.join(timeout=1)

            if self._thread.is_alive():
                raise TimeoutError("Emergency monitor did not stop")

            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            if api.user32.GetAsyncKeyState(api.VK_F12) & 0x8000:
                self._cancel_playback()
                self.triggered.emit()
                return

            self._stop.wait(0.005)
