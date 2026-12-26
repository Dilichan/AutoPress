import logging
from collections.abc import Callable
from threading import Event, Lock

logger = logging.getLogger("autopress.scheduler")


class PlaybackCancellation(Event):
    def __init__(self) -> None:
        super().__init__()
        self._callback_lock = Lock()
        self._callback: Callable[[], None] | None = None

    def _notify(self) -> None:
        if self._callback is not None:
            try:
                self._callback()
            except OSError:
                logger.exception("Native cancellation failed")

    def set(self) -> None:
        with self._callback_lock:
            super().set()
            self._notify()

    def clear(self) -> None:
        with self._callback_lock:
            if self._callback is not None:
                raise RuntimeError(
                    "Cannot reset active playback cancellation"
                )

            super().clear()

    def bind(self, callback: Callable[[], None]) -> None:
        with self._callback_lock:
            if self._callback is not None:
                raise RuntimeError(
                    "Cancellation is already bound"
                )

            self._callback = callback

            if self.is_set():
                self._notify()

    def unbind(self) -> None:
        with self._callback_lock:
            self._callback = None
