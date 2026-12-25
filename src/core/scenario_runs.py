from dataclasses import dataclass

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
        return sum(action.event_index <= event_index for action in self.actions)

    def is_completed(self, event_index: int) -> bool:
        return self.completed_count(event_index) == self.count

    def display_label(self, event_index: int = -1) -> str:
        prefix = f"{self.number:02d}  {self.label}"

        if self.count == 1:
            return prefix

        completed = self.completed_count(event_index)

        if 0 < completed < self.count:
            return f"{prefix} ×{completed}/{self.count}"

        return f"{prefix} ×{self.count}"


def compress_actions(
    actions: list[ScenarioAction],
) -> list[ActionRun]:
    runs: list[ActionRun] = []

    for action in actions:
        if runs and runs[-1].label == action.label:
            runs[-1].actions.append(action)
        else:
            runs.append(ActionRun(actions=[action]))

    return runs
