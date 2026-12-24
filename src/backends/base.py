from abc import ABC, abstractmethod

from src.core.events import InputEvent


class InputBackend(ABC):
    @abstractmethod
    def send(self, event: InputEvent) -> None:
        """Send a single input event."""

    @abstractmethod
    def release_all(self) -> None:
        """Release all keys and buttons held by the backend."""
