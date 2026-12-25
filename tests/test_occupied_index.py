from random import Random

import pytest

from src.core.scenario_geometry import (
    OccupiedIndex,
    Rect,
    place_label_avoiding_trajectory,
)


@pytest.mark.parametrize("cell_size", [32, 64, 128, 256])
@pytest.mark.parametrize("gap", [0, 1, 6, 12, 32])
def test_occupied_index_equivalence(
    cell_size: int,
    gap: int,
) -> None:
    rng = Random(42)
    index = OccupiedIndex(cell_size)
    occupied: list[Rect] = []

    for _ in range(200):
        rect = Rect(
            rng.randint(-2560, 2560),
            rng.randint(-1440, 1440),
            rng.randint(1, 300),
            rng.randint(1, 200),
        )

        index.append(rect)
        occupied.append(rect)

    for _ in range(500):
        query = Rect(
            rng.randint(-3000, 3000),
            rng.randint(-1800, 1800),
            rng.randint(1, 300),
            rng.randint(1, 200),
        )

        expected = any(
            query.intersects(other, gap)
            for other in occupied
        )

        assert index.intersects(query, gap) == expected


@pytest.mark.parametrize("seed", [42, 43, 44, 45, 46])
def test_label_placement_equivalence(seed: int) -> None:
    rng = Random(seed)

    bounds = Rect(0, 0, 1920, 1080)
    occupied: list[Rect] = []
    index = OccupiedIndex()

    trajectory = [
        (rng.randrange(1920), rng.randrange(1080))
        for _ in range(100)
    ]

    for _ in range(100):
        anchor = (
            rng.randrange(1920),
            rng.randrange(1080),
        )

        width = rng.randint(100, 240)
        height = rng.randint(40, 150)

        expected = place_label_avoiding_trajectory(
            anchor, width, height, bounds,
            occupied, trajectory,
        )

        actual = place_label_avoiding_trajectory(
            anchor, width, height, bounds,
            index, trajectory,
        )

        assert actual == expected

        if actual is not None:
            occupied.append(actual)
            index.append(actual)


def test_occupied_index_boundaries() -> None:
    index = OccupiedIndex(64)
    index.append(Rect(0, 0, 64, 64))

    assert not index.intersects(Rect(64, 0, 10, 10))
    assert index.intersects(Rect(64, 0, 10, 10), gap=1)
    assert index.intersects(Rect(63, 63, 10, 10))
    assert not index.intersects(Rect(-64, -64, 64, 64))
