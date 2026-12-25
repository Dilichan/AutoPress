from bisect import bisect_right
from dataclasses import dataclass
from operator import attrgetter

from src.core.scenario import ScenarioAction


@dataclass(slots=True)
class ActionRun:
    actions: list[ScenarioAction]

    @property
    def number(self) -> int:
        return self.actions[0].number

    @property
    def label(self) -> str:
        return self.actions[0].label

    @property
    def count(self) -> int:
        return len(self.actions)

    def completed_count(self, event_index: int) -> int:
        return bisect_right(self.actions, event_index, key=attrgetter("event_index"))

    def is_completed(self, event_index: int) -> bool:
        return not self.actions or self.actions[-1].event_index <= event_index

    def display_label(self, event_index: int = -1) -> str:
        return self.display_label_for_count(self.completed_count(event_index))

    def display_label_for_count(self, completed: int) -> str:
        prefix = f"{self.number:02d}  {self.label}"

        if self.count == 1:
            return prefix

        if 0 < completed < self.count:
            return f"{prefix} ×{completed}/{self.count}"

        return f"{prefix} ×{self.count}"


def compress_actions(
    actions: list[ScenarioAction],
) -> list[ActionRun]:
    runs: list[ActionRun] = []
    previous_index: int | None = None

    for action in actions:
        if previous_index is not None and action.event_index < previous_index:
            raise ValueError("Actions must be ordered by event index")

        previous_index = action.event_index

        if runs and runs[-1].label == action.label:
            runs[-1].actions.append(action)
        else:
            runs.append(ActionRun(actions=[action]))

    return runs
