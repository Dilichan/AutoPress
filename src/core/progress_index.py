from bisect import bisect_right
from collections.abc import Sequence

from src.core.scenario_runs import ActionRun


class ProgressIndex:
    """Index visible action rows by playback event."""

    def __init__(self, runs: Sequence[ActionRun]) -> None:
        entries = sorted(
            (action.event_index, row)
            for row, run in enumerate(runs)
            for action in run.actions
        )

        self._events = [event for event, _ in entries]
        self._rows = [row for _, row in entries]
        self._row_count = len(runs)
        self._runs = tuple(runs)

    def changed_rows(self, previous: int, current: int) -> set[int]:
        if previous == current:
            return set()

        lower = bisect_right(self._events, min(previous, current))
        upper = bisect_right(self._events, max(previous, current))

        if upper - lower > self._row_count * 8:
            return {
                row
                for row, run in enumerate(self._runs)
                if run.completed_count(previous)
                != run.completed_count(current)
            }

        changed: set[int] = set()

        for index in range(lower, upper):
            changed.add(self._rows[index])

            if len(changed) == self._row_count:
                break

        return changed
