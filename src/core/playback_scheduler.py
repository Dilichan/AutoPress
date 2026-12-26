import logging
from threading import Event, Thread
from time import perf_counter_ns

from src.backends.waitable_timer import InterruptibleTimer
from src.core.playback_cancellation import PlaybackCancellation

logger = logging.getLogger("autopress.scheduler")


class PlaybackScheduler:
    def __init__(
        self,
        cancel: Event,
        *,
        high_resolution: bool = True,
    ) -> None:
        self._cancel = cancel
        self._shutdown = Event()
        self._timer: InterruptibleTimer | None = None
        self._worker: Thread | None = None
        self._closed = False
        self._direct_cancel = False

        if high_resolution:
            try:
                self._timer = InterruptibleTimer()
            except OSError:
                logger.warning(
                    "High-resolution timer unavailable",
                    exc_info=True,
                )

        if self._timer is not None and isinstance(
            cancel, PlaybackCancellation
        ):
            try:
                cancel.bind(self._timer.cancel)
                self._direct_cancel = True
            except Exception:
                self._timer.close()
                self._timer = None
                raise

        elif self._timer is not None:
            self._worker = Thread(
                target=self._forward_cancel,
                name="PlaybackCancellation",
                daemon=True,
            )

            try:
                self._worker.start()
            except Exception:
                self._worker = None
                self._timer.close()
                self._timer = None
                raise

    @property
    def backend(self) -> str:
        return "highres" if self._timer is not None else "event"

    def _forward_cancel(self) -> None:
        timer = self._timer

        if timer is None:
            return

        while not self._shutdown.is_set():
            if self._cancel.wait(0.02):
                try:
                    timer.cancel()
                except OSError:
                    logger.exception("Native cancellation failed")
                return

    def wait_until(self, deadline_ns: int) -> bool:
        if self._closed:
            raise RuntimeError("Scheduler is closed")

        while True:
            if self._cancel.is_set():
                return True

            remaining = deadline_ns - perf_counter_ns()

            if remaining <= 0:
                return self._cancel.is_set()

            if self._timer is None:
                return self._cancel.wait(remaining / 1e9)

            try:
                cancelled = self._timer.wait_interruptible(
                    min(remaining, 20_000_000)
                )
            except OSError:
                logger.warning(
                    "Native timer failed; using Event.wait",
                    exc_info=True,
                )
                self._close_native()
                continue

            if cancelled:
                return True

    def _close_native(self) -> None:
        self._shutdown.set()

        if self._direct_cancel:
            assert isinstance(self._cancel, PlaybackCancellation)
            self._cancel.unbind()
            self._direct_cancel = False

        if self._worker is not None:
            self._worker.join()
            self._worker = None

        if self._timer is not None:
            self._timer.close()
            self._timer = None

    def close(self) -> None:
        if not self._closed:
            self._close_native()
            self._closed = True
