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
