from random import Random

import pytest

from src.core.scenario import ScenarioAction
from src.core.scenario_runs import ActionRun


def make_run(indices: list[int]) -> ActionRun:
    return ActionRun([
        ScenarioAction(
            number=i + 1,
            event_index=index,
            time=index * 0.001,
            label="A",
            position=None,
        )
        for i, index in enumerate(indices)
    ])


@pytest.mark.parametrize("size", [1, 10, 1000, 10000, 100000, 1000000])
def test_large_run(size: int) -> None:
    run = make_run(list(range(size)))

    for index in (-1, 0, size // 2, size - 1, size, -1):
        expected = max(0, min(size, index + 1))

        assert run.completed_count(index) == expected
        assert run.is_completed(index) == (expected == size)


@pytest.mark.parametrize("seed", range(10))
def test_linear_search_equivalence(seed: int) -> None:
    rng = Random(seed)
    indices = sorted(rng.randrange(10000) for _ in range(10000))
    run = make_run(indices)

    for _ in range(100):
        index = rng.randrange(-1, 11000)
        expected = sum(value <= index for value in indices)

        assert run.completed_count(index) == expected
        assert run.is_completed(index) == (expected == len(indices))


def test_duplicate_indices() -> None:
    run = make_run([2, 2, 2, 5, 5, 10])

    for index, expected in [
        (-1, 0), (1, 0), (2, 3), (4, 3),
        (5, 5), (9, 5), (10, 6), (11, 6),
    ]:
        assert run.completed_count(index) == expected


def test_reverse_progress() -> None:
    run = make_run(list(range(1000)))

    for index in range(999, -2, -1):
        assert run.completed_count(index) == index + 1


def test_empty_run() -> None:
    run = ActionRun([])

    assert run.completed_count(100) == 0
    assert run.is_completed(100)


def test_ordered_append() -> None:
    run = make_run([1, 3, 5])
    run.actions.append(
        ScenarioAction(
            number=4,
            event_index=7,
            time=0.007,
            label="A",
            position=None,
        )
    )

    assert run.completed_count(5) == 3
    assert not run.is_completed(5)
    assert run.is_completed(7)
