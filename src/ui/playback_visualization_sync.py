from typing import Protocol

from src.core.events import Macro
from src.core.player import PlaybackProgress
from src.core.scenario import Scenario, build_scenario

PLAYBACK_POLL_INTERVAL_MS = 30


class VisualizationTarget(Protocol):
    def set_scenario(self, scenario: Scenario) -> None: ...

    def set_progress(self, event_index: int) -> None: ...


class PlaybackVisualizationSync:
    def __init__(self, target: VisualizationTarget) -> None:
        self._target = target
        self._rendered_macro: Macro | None = None

    def refresh(self, macro: Macro, progress: int = -1) -> None:
        self._target.set_scenario(build_scenario(macro))
        self._rendered_macro = macro
        self._target.set_progress(progress)

    def update(
        self,
        original: Macro,
        cycle_macro: Macro | None,
        snapshot: PlaybackProgress,
    ) -> None:
        macro = cycle_macro or original

        if self._rendered_macro is not macro:
            self.refresh(macro, snapshot.event_index)
        else:
            self._target.set_progress(snapshot.event_index)
