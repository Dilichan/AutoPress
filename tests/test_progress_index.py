from random import Random

import pytest

from src.core.progress_index import ProgressIndex
from src.core.scenario import ScenarioAction
from src.core.scenario_runs import ActionRun


def make_run(indices: list[int]) -> ActionRun:
    return ActionRun([
        ScenarioAction(i + 1, index, index * 0.001, "A", None)
        for i, index in enumerate(indices)
    ])


@pytest.mark.parametrize("previous,current,expected", [
    (-1, 0, set()),
    (0, 1, {0}),
    (1, 2, {1}),
    (2, 3, {0}),
    (3, 4, set()),
    (4, 5, {0, 1}),
    (5, -1, {0, 1}),
    (5, 5, set()),
    (100, 5, set()),
])
def test_changed_rows(
    previous: int,
    current: int,
    expected: set[int],
) -> None:
    index = ProgressIndex([
        make_run([1, 3, 5]),
        make_run([2, 5]),
    ])

    assert index.changed_rows(previous, current) == expected


@pytest.mark.parametrize("seed", range(10))
def test_index_equivalence(seed: int) -> None:
    rng = Random(seed)

    runs = [
        make_run(sorted(rng.randrange(10000) for _ in range(100)))
        for _ in range(100)
    ]

    index = ProgressIndex(runs)

    for _ in range(100):
        previous = rng.randrange(-1, 11000)
        current = rng.randrange(-1, 11000)

        expected = {
            row
            for row, run in enumerate(runs)
            if run.completed_count(previous)
            != run.completed_count(current)
        }

        assert index.changed_rows(previous, current) == expected


def test_empty_index() -> None:
    assert ProgressIndex([]).changed_rows(-1, 100) == set()


def test_large_index() -> None:
    index = ProgressIndex([
        make_run(list(range(1000000))),
    ])

    assert index.changed_rows(-1, 999999) == {0}
    assert index.changed_rows(999999, -1) == {0}
    assert index.changed_rows(100, 101) == {0}
    assert index.changed_rows(1000000, 1000001) == set()
