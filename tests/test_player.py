from src.core.events import Macro, MouseMoveEvent
from src.core.player import MacroPlayer
from tests.mock_backend import MockBackend


def test_playback() -> None:
    backend = MockBackend()
    player = MacroPlayer(backend)

    macro = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(time=0.0, x=100, y=200),
            MouseMoveEvent(time=0.01, x=300, y=400),
        ],
    )

    player.play(macro)

    assert backend.events == macro.events
    assert backend.release_count >= 1


def test_empty_macro() -> None:
    backend = MockBackend()
    player = MacroPlayer(backend)

    player.play(Macro(duration=0))

    assert not backend.events


def test_emergency_stop() -> None:
    from threading import Thread
    from time import monotonic, sleep

    backend = MockBackend()
    player = MacroPlayer(backend)

    macro = Macro(
        duration=60,
        events=[MouseMoveEvent(time=30, x=100, y=200)],
    )

    worker = Thread(target=player.play, args=(macro,), daemon=True)
    worker.start()

    deadline = monotonic() + 2

    while not player.is_playing and monotonic() < deadline:
        sleep(0.001)

    player.stop()
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert not player.is_playing
    assert not backend.events
    assert backend.release_count >= 1


def test_backend_failure() -> None:
    import pytest

    class FailingBackend(MockBackend):
        def send(self, event):
            raise OSError("Input failed")

    backend = FailingBackend()
    player = MacroPlayer(backend)

    macro = Macro(
        duration=0.1,
        events=[MouseMoveEvent(time=0, x=100, y=200)],
    )

    with pytest.raises(OSError):
        player.play(macro)

    assert not player.is_playing
    assert backend.release_count >= 1


def test_cancel_before_playback() -> None:
    from threading import Event

    backend = MockBackend()
    player = MacroPlayer(backend)
    cancel = Event()
    cancel.set()

    macro = Macro(
        duration=1,
        events=[MouseMoveEvent(time=0, x=100, y=200)],
    )

    player.play(macro, cancel=cancel)

    assert not backend.events
    assert not player.is_playing
    assert backend.release_count >= 1


def test_release_retry() -> None:
    class TemporaryFailureBackend(MockBackend):
        def __init__(self) -> None:
            super().__init__()
            self.attempts = 0

        def release_all(self) -> None:
            self.attempts += 1

            if self.attempts < 3:
                raise OSError("Temporary release failure")

            super().release_all()

    backend = TemporaryFailureBackend()
    player = MacroPlayer(backend)

    player.play(Macro(duration=0))

    assert backend.attempts == 3
    assert backend.release_count == 1
    assert not player.is_playing
