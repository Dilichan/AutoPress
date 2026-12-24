from threading import Event, Lock
from time import perf_counter, sleep

from src.backends.base import InputBackend
from src.core.events import Macro


class MacroPlayer:
    def __init__(self, backend: InputBackend):
        self.backend = backend
        self._stop = Event()
        self._lock = Lock()
        self._state_lock = Lock()

    @property
    def is_playing(self) -> bool:
        with self._state_lock:
            return self._lock.locked()

    def stop(self) -> None:
        with self._state_lock:
            self._stop.set()

    def _release_inputs(self) -> None:
        for attempt in range(3):
            try:
                self.backend.release_all()
                return
            except Exception:
                if attempt == 2:
                    raise
                sleep(0.02)

    def play(
        self,
        macro: Macro,
        repeat: bool = False,
        cancel: Event | None = None,
    ) -> None:
        with self._state_lock:
            if not self._lock.acquire(blocking=False):
                raise RuntimeError("Playback is already running")

            self._stop = cancel if cancel is not None else Event()

        try:
            if not macro.events:
                return

            while not self._stop.is_set():
                started = perf_counter()

                for event in macro.events:
                    delay = max(
                        0.0,
                        started + event.time - perf_counter(),
                    )

                    if self._stop.wait(delay):
                        return

                    self.backend.send(event)

                remaining = max(
                    0.0,
                    started + macro.duration - perf_counter(),
                )

                if self._stop.wait(remaining):
                    return

                if not repeat:
                    break

                self._release_inputs()

        finally:
            try:
                self._release_inputs()
            finally:
                with self._state_lock:
                    self._lock.release()

