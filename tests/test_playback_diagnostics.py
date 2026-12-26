import pytest

from src.core.events import Macro, MouseMoveEvent
from src.core.playback_diagnostics import compare_macros


def test_exact_playback_diagnostics() -> None:
    macro = Macro(
        duration=1,
        events=[MouseMoveEvent(time=0.5, x=100, y=200)],
    )

    result = compare_macros(macro, macro)

    assert result.changed_events == 0
    assert result.total_events == 1
    assert result.max_position_delta_px == 0
    assert result.max_time_delta_ms == 0
    assert result.duration_delta_ms == 0


def test_modified_scenario_diagnostics() -> None:
    original = Macro(
        duration=1,
        events=[MouseMoveEvent(time=0.5, x=100, y=200)],
    )

    actual = Macro(
        duration=1.001,
        events=[MouseMoveEvent(time=0.5005, x=101, y=199)],
    )

    result = compare_macros(original, actual)

    assert result.changed_events == 1
    assert result.total_events == 1
    assert result.max_position_delta_px == 1
    assert result.max_time_delta_ms == pytest.approx(0.5)
    assert result.duration_delta_ms == pytest.approx(1.0)


def test_event_count_mismatch() -> None:
    original = Macro(
        duration=1,
        events=[MouseMoveEvent(time=0.5, x=100, y=200)],
    )

    with pytest.raises(ValueError, match="Event count mismatch"):
        compare_macros(original, Macro(duration=1))


def test_interval_diagnostics() -> None:
    original = Macro(
        duration=2,
        events=[
            MouseMoveEvent(time=0.5, x=100, y=100),
            MouseMoveEvent(time=1.0, x=200, y=200),
        ],
    )

    actual = Macro(
        duration=2,
        events=[
            MouseMoveEvent(time=0.501, x=100, y=100),
            MouseMoveEvent(time=1.002, x=200, y=200),
        ],
    )

    result = compare_macros(original, actual)

    assert result.max_time_delta_ms == pytest.approx(2.0)
    assert result.max_interval_delta_ms == pytest.approx(1.0)
