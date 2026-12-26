from random import Random

import pytest

from src.core.scenario_geometry import (
    Rect,
    TrajectoryIndex,
    intersects_trajectory,
)


@pytest.mark.parametrize("cell_size", [16, 32, 64, 128, 256])
@pytest.mark.parametrize("padding", [0, 1, 6, 12, 32])
def test_index_matches_direct_intersection(
    cell_size: int,
    padding: int,
) -> None:
    rng = Random(42)

    trajectory = [
        (rng.randint(-2560, 2560), rng.randint(-1440, 1440))
        for _ in range(100)
    ]

    index = TrajectoryIndex(trajectory, cell_size)

    for _ in range(200):
        rect = Rect(
            rng.randint(-3000, 3000),
            rng.randint(-1800, 1800),
            rng.randint(1, 300),
            rng.randint(1, 200),
        )

        assert index.intersects(rect, padding) == intersects_trajectory(
            rect, trajectory, padding
        )


@pytest.mark.parametrize(
    "trajectory",
    [
        [],
        [(0, 0)],
        [(64, 64), (64, 64)],
        [(-2560, -1440), (2560, 1440)],
        [(2560, -1440), (-2560, 1440)],
        [(-2560, 64), (2560, 64)],
        [(64, -1440), (64, 1440)],
        [(0, 0), (100000, 100000)],
    ],
)
def test_index_boundary_cases(
    trajectory: list[tuple[int, int]],
) -> None:
    index = TrajectoryIndex(trajectory)

    for x in [-128, -64, -1, 0, 1, 63, 64, 65, 128]:
        for y in [-128, -64, -1, 0, 1, 63, 64, 65, 128]:
            rect = Rect(x, y, 16, 16)

            for padding in (0, 6, 12):
                assert index.intersects(
                    rect, padding
                ) == intersects_trajectory(
                    rect, trajectory, padding
                )


def test_intersection_cache() -> None:
    index = TrajectoryIndex([(0, 0), (500, 500)])

    hit = Rect(100, 100, 50, 50)
    miss = Rect(100, 300, 50, 50)

    for _ in range(100):
        assert index.intersects(hit)
        assert not index.intersects(miss)

    assert len(index._intersection_cache) == 2


def test_intersection_cache_respects_padding() -> None:
    index = TrajectoryIndex([(0, 0), (500, 0)])
    rect = Rect(100, 10, 50, 50)

    assert not index.intersects(rect, padding=0)
    assert index.intersects(rect, padding=12)
    assert len(index._intersection_cache) == 2
