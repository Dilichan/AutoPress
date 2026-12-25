from src.core.events import Macro, MouseMoveEvent
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
from src.core.player import MacroPlayer
from src.core.screen_bounds import ScreenBounds
from src.core.variation_scenario import build_variation_scenario
from tests.mock_backend import MockBackend


class BoundedBackend(MockBackend):
    def screen_bounds(self) -> ScreenBounds:
        return ScreenBounds(0, 0, 2560, 1440)


def test_variation_playback(monkeypatch):
    backend = BoundedBackend()
    player = MacroPlayer(backend)

    original = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            MouseMoveEvent(time=0.01, x=300, y=400),
        ],
    )

    snapshot = original.model_dump()
    parameters = PlaybackParameters(5, 0.3)
    seed = 42

    monkeypatch.setattr(
        "src.core.player.generate_variation_seed",
        lambda: seed,
    )

    expected = build_variation_scenario(
        original,
        parameters,
        backend.screen_bounds(),
        seed,
    )

    player.play(
        original,
        mode=PlaybackMode.VARIATION,
        parameters=parameters,
    )

    actual, progress = player.cycle_snapshot()

    assert actual == expected
    assert actual is not original
    assert backend.events == expected.events
    assert original.model_dump() == snapshot
    assert progress.cycle == 1
    assert progress.event_index == 1
