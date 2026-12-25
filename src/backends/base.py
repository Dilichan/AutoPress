from abc import ABC, abstractmethod

from src.core.events import InputEvent
from src.core.screen_bounds import ScreenBounds


class InputBackend(ABC):
    def screen_bounds(self) -> ScreenBounds | None:
        return None

    @abstractmethod
    def send(self, event: InputEvent) -> None:
        """Send a single input event."""

    @abstractmethod
    def release_all(self) -> None:
        """Release all keys and buttons held by the backend."""
