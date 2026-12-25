import pytest

from src.core.events import Macro, MouseMoveEvent
from src.core.playback_parameters import PlaybackParameters
from src.core.screen_bounds import ScreenBounds
from tests.random_scenario import build_random_test_scenario


@pytest.mark.parametrize("seed", range(100))
def test_random_scenario_limits(seed: int) -> None:
    original = Macro(
        duration=3,
        events=[
            MouseMoveEvent(time=1, x=100, y=200),
            MouseMoveEvent(time=2, x=300, y=400),
        ],
    )

    parameters = PlaybackParameters(5, 0.3)
    bounds = ScreenBounds(0, 0, 2560, 1440)

    scenario = build_random_test_scenario(
        original, parameters, bounds, seed
    )

    assert scenario == build_random_test_scenario(
        original, parameters, bounds, seed
    )

    previous = 0.0

    for before, after in zip(
        original.events, scenario.events, strict=True
    ):
        assert isinstance(before, MouseMoveEvent)
        assert isinstance(after, MouseMoveEvent)

        assert abs(after.x - before.x) <= 5
        assert abs(after.y - before.y) <= 5
        assert 0.997 <= after.time - previous <= 1.003
        previous = after.time
