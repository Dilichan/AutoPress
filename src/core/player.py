from threading import Event
from time import perf_counter

from src.backends.base import InputBackend
from src.core.events import Macro


class MacroPlayer:
    def __init__(self, backend: InputBackend):
        self.backend = backend
        self._stop = Event()

    def stop(self) -> None:
        self._stop.set()

    def play(self, macro: Macro, repeat: bool = False) -> None:
        self._stop.clear()

        if not macro.events:
            return

        try:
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

                self.backend.release_all()

                if not repeat:
                    break
        finally:
            self.backend.release_all()
