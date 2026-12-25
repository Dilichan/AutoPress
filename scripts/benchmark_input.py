from array import array
from time import perf_counter_ns

from src.backends.base import InputBackend
from src.core.events import InputEvent, KeyboardEvent, MouseButtonEvent
from src.core.screen_bounds import ScreenBounds


class MeasuredInputBackend(InputBackend):
    def __init__(self, bounds: ScreenBounds) -> None:
        self._bounds = bounds
        self.events: list[InputEvent] = []
        self.timestamps_ns: array[int] = array("Q")
        self.release_offsets: list[int] = []
        self.release_timestamps_ns: list[int] = []
        self.held_keys: set[tuple[int, int, bool]] = set()
        self.held_buttons: set[str] = set()
        self.released_keys = 0
        self.released_buttons = 0

    def screen_bounds(self) -> ScreenBounds:
        return self._bounds

    def send(self, event: InputEvent) -> None:
        self.timestamps_ns.append(perf_counter_ns())
        self.events.append(event)

        if isinstance(event, KeyboardEvent):
            key = (event.vk, event.scan, event.extended)

            if event.pressed:
                self.held_keys.add(key)
            else:
                self.held_keys.discard(key)

        elif isinstance(event, MouseButtonEvent):
            if event.pressed:
                self.held_buttons.add(event.button)
            else:
                self.held_buttons.discard(event.button)

    def release_all(self) -> None:
        self.release_offsets.append(len(self.events))
        self.release_timestamps_ns.append(perf_counter_ns())

        self.released_keys += len(self.held_keys)
        self.released_buttons += len(self.held_buttons)

        self.held_keys.clear()
        self.held_buttons.clear()
