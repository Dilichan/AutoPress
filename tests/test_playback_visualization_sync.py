from src.core.events import Macro, MouseMoveEvent
from src.core.player import PlaybackProgress
from src.core.scenario import Scenario, build_scenario
from src.ui.playback_visualization_sync import (
    PlaybackVisualizationSync,
)


class RecordingTarget:
    def __init__(self) -> None:
        self.scenarios: list[Scenario] = []
        self.progress: list[int] = []

    def set_scenario(self, scenario: Scenario) -> None:
        self.scenarios.append(scenario)

    def set_progress(self, event_index: int) -> None:
        self.progress.append(event_index)


def make_macro() -> Macro:
    return Macro(
        duration=1,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            MouseMoveEvent(time=0.5, x=300, y=400),
        ],
    )


def test_initial_refresh() -> None:
    target = RecordingTarget()
    sync = PlaybackVisualizationSync(target)
    macro = make_macro()

    sync.refresh(macro)

    assert target.scenarios == [build_scenario(macro)]
    assert target.progress == [-1]


def test_progress_does_not_rebuild_scenario() -> None:
    target = RecordingTarget()
    sync = PlaybackVisualizationSync(target)
    macro = make_macro()

    sync.refresh(macro)

    for index in range(2):
        sync.update(
            macro, macro, PlaybackProgress(1, index, 2)
        )

    assert len(target.scenarios) == 1
    assert target.progress == [-1, 0, 1]


def test_new_variation_rebuilds_scenario() -> None:
    target = RecordingTarget()
    sync = PlaybackVisualizationSync(target)
    original = make_macro()
    first = original.model_copy(deep=True)
    second = original.model_copy(deep=True)

    sync.update(
        original, first, PlaybackProgress(1, 1, 2)
    )
    sync.update(
        original, second, PlaybackProgress(2, -1, 2)
    )

    assert len(target.scenarios) == 2
    assert target.progress == [1, -1]


def test_original_fallback() -> None:
    target = RecordingTarget()
    sync = PlaybackVisualizationSync(target)
    original = make_macro()

    sync.update(
        original, None, PlaybackProgress()
    )

    assert target.scenarios == [build_scenario(original)]
    assert target.progress == [-1]


def test_refresh_after_playback() -> None:
    target = RecordingTarget()
    sync = PlaybackVisualizationSync(target)
    original = make_macro()
    variation = original.model_copy(deep=True)

    sync.update(
        original, variation, PlaybackProgress(1, 1, 2)
    )
    sync.refresh(original)

    assert len(target.scenarios) == 2
    assert target.scenarios[-1] == build_scenario(original)
    assert target.progress == [1, -1]
