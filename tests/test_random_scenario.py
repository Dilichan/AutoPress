import pytest

from src.core.events import Macro, MouseMoveEvent
from src.core.playback_parameters import PlaybackParameters
from src.core.screen_bounds import ScreenBounds
from src.core.variation_scenario import build_variation_scenario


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

    scenario = build_variation_scenario(
        original, parameters, bounds, seed
    )

    assert scenario == build_variation_scenario(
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


@pytest.mark.parametrize("seed", range(100))
def test_random_hold_duration(seed: int) -> None:
    from src.core.events import KeyboardEvent, MouseButtonEvent

    original = Macro(
        duration=4,
        events=[
            KeyboardEvent(time=0, vk=65, scan=30, pressed=True),
            MouseButtonEvent(
                time=1, x=100, y=200, button="left", pressed=True
            ),
            KeyboardEvent(time=2, vk=65, scan=30, pressed=False),
            MouseButtonEvent(
                time=3, x=100, y=200, button="left", pressed=False
            ),
        ],
    )

    scenario = build_variation_scenario(
        original,
        PlaybackParameters(5, 0.3),
        ScreenBounds(0, 0, 2560, 1440),
        seed,
    )

    keyboard_hold = scenario.events[2].time - scenario.events[0].time
    mouse_hold = scenario.events[3].time - scenario.events[1].time

    assert 1.994 - 1e-9 <= keyboard_hold <= 2.006 + 1e-9
    assert 1.994 - 1e-9 <= mouse_hold <= 2.006 + 1e-9

    for before, after in zip(
        original.events, scenario.events, strict=True
    ):
        excluded = {"time", "x", "y"}
        assert before.model_dump(exclude=excluded) == after.model_dump(
            exclude=excluded
        )


def test_random_scenario_zero_tolerance() -> None:
    original = Macro(
        duration=1,
        events=[MouseMoveEvent(time=0.5, x=100, y=200)],
    )

    scenario = build_variation_scenario(
        original,
        PlaybackParameters(0, 0),
        ScreenBounds(0, 0, 2560, 1440),
        seed=42,
    )

    assert scenario == original
    assert scenario is not original


@pytest.mark.parametrize("seed", range(100))
def test_random_scenario_screen_edges(seed: int) -> None:
    bounds = ScreenBounds(0, 0, 2560, 1440)

    original = Macro(
        duration=1,
        events=[
            MouseMoveEvent(time=0, x=0, y=0),
            MouseMoveEvent(time=1, x=2559, y=1439),
        ],
    )

    snapshot = original.model_dump()

    scenario = build_variation_scenario(
        original,
        PlaybackParameters(5, 0.3),
        bounds,
        seed,
    )

    for event in scenario.events:
        assert isinstance(event, MouseMoveEvent)
        assert bounds.contains(event.x, event.y)

    assert original.model_dump() == snapshot


def test_random_scenario_playback() -> None:
    import logging

    from src.core.player import MacroPlayer
    from src.core.variation_scenario import generate_variation_seed
    from tests.mock_backend import MockBackend

    original = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            MouseMoveEvent(time=0.01, x=300, y=400),
        ],
    )

    snapshot = original.model_dump()
    seed = generate_variation_seed()

    logging.getLogger("autopress.test").info(
        "Random test scenario seed=%d", seed
    )

    scenario = build_variation_scenario(
        original,
        PlaybackParameters(5, 0.3),
        ScreenBounds(0, 0, 2560, 1440),
        seed,
    )

    backend = MockBackend()
    player = MacroPlayer(backend)
    player.play(scenario)

    actual, progress = player.cycle_snapshot()

    assert actual == scenario
    assert backend.events == scenario.events
    assert original.model_dump() == snapshot
    assert progress.event_index == 1
    assert backend.release_count >= 1


def test_variation_outside_screen_coordinates():
    original = Macro(
        duration=1.0,
        events=[
            MouseMoveEvent(time=0.0, x=-523, y=514),
            MouseMoveEvent(time=0.2, x=3001, y=700),
            MouseMoveEvent(time=0.4, x=1000, y=-169),
            MouseMoveEvent(time=0.6, x=1000, y=1556),
        ],
    )

    snapshot = original.model_dump()
    bounds = ScreenBounds(0, 0, 2560, 1440)
    parameters = PlaybackParameters(5, 0.3)

    for seed in range(10):
        scenario = build_variation_scenario(
            original, parameters, bounds, seed
        )

        for before, after in zip(
            original.events, scenario.events, strict=True
        ):
            assert isinstance(before, MouseMoveEvent)
            assert isinstance(after, MouseMoveEvent)

            base_x, base_y = bounds.clamp(before.x, before.y)

            assert bounds.contains(after.x, after.y)
            assert abs(after.x - base_x) <= 5
            assert abs(after.y - base_y) <= 5

    assert original.model_dump() == snapshot
