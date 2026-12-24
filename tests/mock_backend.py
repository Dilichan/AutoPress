from src.backends.base import InputBackend
from src.core.events import InputEvent


class MockBackend(InputBackend):
    def __init__(self) -> None:
        self.events: list[InputEvent] = []
        self.release_count = 0

    def send(self, event: InputEvent) -> None:
        self.events.append(event)

    def release_all(self) -> None:
        self.release_count += 1
