from threading import Lock
from time import perf_counter

from src.core.events import InputEvent, Macro


class MacroRecorder:
    def __init__(self) -> None:
        self._lock = Lock()
        self._started: float | None = None
        self._events: list[InputEvent] = []

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._started is not None

    def start(self) -> None:
        with self._lock:
            if self._started is not None:
                raise RuntimeError("Recording is already running")

            self._events = []
            self._started = perf_counter()

    def record(self, event: InputEvent) -> None:
        with self._lock:
            if self._started is None:
                return

            elapsed = perf_counter() - self._started

            self._events.append(
                event.model_copy(update={"time": elapsed})
            )

    def stop(self) -> Macro:
        with self._lock:
            if self._started is None:
                raise RuntimeError("Recording is not running")

            duration = perf_counter() - self._started

            macro = Macro(
                duration=duration,
                events=self._events.copy(),
            )

            self._started = None
            self._events = []

            return macro

    def cancel(self) -> None:
        with self._lock:
            self._started = None
            self._events = []
