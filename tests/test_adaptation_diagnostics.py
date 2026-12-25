from src.core.events import Macro, MouseMoveEvent
from src.core.playback_diagnostics import compare_macros
from src.core.playback_parameters import PlaybackParameters
from src.core.screen_bounds import ScreenBounds
from src.core.variation_scenario import build_variation_scenario


def test_adaptation_diagnostics():
    original = Macro(
        duration=1.0,
        events=[
            MouseMoveEvent(time=0.0, x=-523, y=514),
            MouseMoveEvent(time=0.2, x=3001, y=700),
            MouseMoveEvent(time=0.4, x=1000, y=-169),
            MouseMoveEvent(time=0.6, x=1000, y=1556),
            MouseMoveEvent(time=0.8, x=1000, y=700),
        ],
    )

    bounds = ScreenBounds(0, 0, 2560, 1440)
    parameters = PlaybackParameters(5, 0.3)
    snapshot = original.model_dump()

    for seed in range(100):
        actual = build_variation_scenario(
            original, parameters, bounds, seed
        )

        diagnostics = compare_macros(original, actual, bounds)

        assert diagnostics.adapted_points == 4
        assert diagnostics.max_adaptation_delta_px == 523
        assert 0 <= diagnostics.max_position_delta_px <= 5

    assert original.model_dump() == snapshot


def test_exact_diagnostics_without_adaptation():
    original = Macro(
        duration=1.0,
        events=[
            MouseMoveEvent(time=0.0, x=-523, y=514),
        ],
    )

    diagnostics = compare_macros(original, original)

    assert diagnostics.changed_events == 0
    assert diagnostics.adapted_points == 0
    assert diagnostics.max_adaptation_delta_px == 0
    assert diagnostics.max_position_delta_px == 0
    assert diagnostics.max_time_delta_ms == 0
    assert diagnostics.max_interval_delta_ms == 0
    assert diagnostics.duration_delta_ms == 0
