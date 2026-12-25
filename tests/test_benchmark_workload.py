import pytest

from scripts.benchmark_scenario import HEIGHT, PATTERNS, WIDTH, create_scenario
from scripts.benchmark_workload import create_macro, validate_variation
from src.core.playback_diagnostics import compare_macros
from src.core.playback_parameters import PlaybackParameters
from src.core.scenario import build_scenario
from src.core.screen_bounds import ScreenBounds
from src.core.variation_scenario import build_variation_scenario


@pytest.mark.parametrize("pattern", PATTERNS)
def test_benchmark_workload(pattern: str) -> None:
    points = 1000
    actions = 50
    exact = pattern == "keyboard_exact"
    workload = "keyboard_only" if exact else pattern

    parameters = PlaybackParameters()
    bounds = ScreenBounds(0, 0, WIDTH, HEIGHT)

    source = create_scenario(points, actions, workload, 42)
    original = create_macro(source, points)
    snapshot = original.model_dump_json()

    assert len(build_scenario(original).actions) == actions

    variants: set[str] = set()

    for seed in (42, 43, 44):
        actual = (
            original
            if exact
            else build_variation_scenario(
                original, parameters, bounds, seed
            )
        )

        diagnostics = compare_macros(original, actual)
        scenario = build_scenario(actual)

        assert len(actual.events) == len(original.events)
        assert len(scenario.actions) == actions
        assert original.model_dump_json() == snapshot

        if exact:
            assert diagnostics.changed_events == 0
            assert actual.model_dump_json() == snapshot
        else:
            validate_variation(
                original, actual, parameters, bounds
            )

            assert diagnostics.changed_events > 0
            assert diagnostics.max_position_delta_px <= 5

        variants.add(actual.model_dump_json())

    assert len(variants) == (1 if exact else 3)
