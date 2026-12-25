import pytest

from src.core.events import Macro, MouseMoveEvent
from src.core.playback_parameters import PlaybackParameters
from src.core.screen_bounds import ScreenBounds
from src.core.test_scenario import build_test_scenario


@pytest.mark.parametrize("direction", [-1, 1])
def test_boundary_scenario(direction: int) -> None:
    original = Macro(
        duration=2,
        events=[
            MouseMoveEvent(time=0.5, x=100, y=200),
            MouseMoveEvent(time=1, x=300, y=400),
        ],
    )
    snapshot = original.model_dump()

    scenario = build_test_scenario(
        original,
        PlaybackParameters(),
        ScreenBounds(0, 0, 1920, 1080),
        direction,
    )

    assert scenario.events[0].time == pytest.approx(
        0.5 * (1 + direction * 0.003)
    )
    assert scenario.duration == pytest.approx(
        2 * (1 + direction * 0.003)
    )

    event = scenario.events[0]
    assert isinstance(event, MouseMoveEvent)
    assert event.x == 100 + direction * 5
    assert event.y == 200 + direction * 5
    assert original.model_dump() == snapshot


def test_zero_tolerance() -> None:
    original = Macro(
        duration=1,
        events=[MouseMoveEvent(time=0.5, x=100, y=200)],
    )

    scenario = build_test_scenario(
        original,
        PlaybackParameters(0, 0),
        ScreenBounds(0, 0, 1920, 1080),
    )

    assert scenario == original
    assert scenario is not original


def test_screen_boundary() -> None:
    original = Macro(
        duration=0,
        events=[MouseMoveEvent(time=0, x=1919, y=1079)],
    )

    scenario = build_test_scenario(
        original,
        PlaybackParameters(),
        ScreenBounds(0, 0, 1920, 1080),
    )

    assert scenario.events == original.events


@pytest.mark.parametrize("direction", [-1, 1])
def test_keyboard_hold_duration(direction: int) -> None:
    from src.core.events import KeyboardEvent

    original = Macro(
        duration=2,
        events=[
            KeyboardEvent(time=0.5, vk=65, scan=30, pressed=True),
            KeyboardEvent(time=1.5, vk=65, scan=30, pressed=False),
        ],
    )

    scenario = build_test_scenario(
        original,
        PlaybackParameters(),
        ScreenBounds(0, 0, 1920, 1080),
        direction,
    )

    hold = scenario.events[1].time - scenario.events[0].time

    assert hold == pytest.approx(1 + direction * 0.003)
    assert isinstance(scenario.events[0], KeyboardEvent)
    assert isinstance(scenario.events[1], KeyboardEvent)
    assert scenario.events[0].pressed
    assert not scenario.events[1].pressed


def test_invalid_original_position() -> None:
    original = Macro(
        duration=0,
        events=[MouseMoveEvent(time=0, x=2000, y=100)],
    )

    with pytest.raises(ValueError, match="outside screen"):
        build_test_scenario(
            original,
            PlaybackParameters(),
            ScreenBounds(0, 0, 1920, 1080),
        )
