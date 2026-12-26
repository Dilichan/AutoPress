from src.core.events import Macro, MouseMoveEvent
from src.core.playback_diagnostics import compare_macros
from src.core.player import MacroPlayer
from tests.mock_backend import MockBackend


def test_prepared_scenario_playback() -> None:
    original = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            MouseMoveEvent(time=0.01, x=300, y=400),
        ],
    )

    snapshot = original.model_dump()

    scenario = original.model_copy(
        deep=True,
        update={
            "events": [
                MouseMoveEvent(time=0, x=105, y=195),
                MouseMoveEvent(time=0.01003, x=295, y=405),
            ],
        },
    )

    backend = MockBackend()
    player = MacroPlayer(backend)
    player.play(scenario)

    actual, progress = player.cycle_snapshot()

    assert actual == scenario
    assert backend.events == scenario.events
    assert original.model_dump() == snapshot
    assert progress.cycle == 1
    assert progress.event_index == 1
    assert progress.total_events == 2
    assert backend.release_count >= 1

    diagnostics = compare_macros(original, scenario)

    assert diagnostics.changed_events == 2
    assert diagnostics.max_position_delta_px == 5


def test_exact_scenario_diagnostics() -> None:
    macro = Macro(
        duration=0,
        events=[MouseMoveEvent(time=0, x=100, y=200)],
    )

    diagnostics = compare_macros(macro, macro)

    assert diagnostics.changed_events == 0
    assert diagnostics.max_position_delta_px == 0
    assert diagnostics.max_time_delta_ms == 0
    assert diagnostics.duration_delta_ms == 0


def test_bounded_scenario_integration() -> None:
    from src.core.playback_parameters import PlaybackParameters
    from src.core.screen_bounds import ScreenBounds
    from src.core.test_scenario import build_test_scenario

    original = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            MouseMoveEvent(time=0.01, x=300, y=400),
        ],
    )

    snapshot = original.model_dump()

    scenario = build_test_scenario(
        original,
        PlaybackParameters(5, 0.3),
        ScreenBounds(0, 0, 1920, 1080),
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

    diagnostics = compare_macros(original, scenario)

    assert diagnostics.changed_events == 2
    assert diagnostics.max_position_delta_px == 5
