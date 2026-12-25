from random import Random

import pytest

from src.core.scenario_geometry import (
    OccupiedIndex,
    Rect,
    _free_grid_positions,
)


@pytest.mark.parametrize("seed", [42, 43, 44, 45, 46])
@pytest.mark.parametrize("gap", [0, 1, 6, 12, 32])
@pytest.mark.parametrize("indexed", [False, True])
def test_free_grid_positions_equivalence(
    seed: int,
    gap: int,
    indexed: bool,
) -> None:
    rng = Random(seed)

    for _ in range(100):
        bounds = Rect(
            rng.randint(-2000, 2000),
            rng.randint(-2000, 2000),
            rng.randint(100, 800),
            rng.randint(100, 600),
        )

        width = rng.randint(10, 160)
        height = rng.randint(10, 120)

        rectangles = [
            Rect(
                rng.randint(bounds.x - 200, bounds.right + 200),
                rng.randint(bounds.y - 200, bounds.bottom + 200),
                rng.randint(1, 250),
                rng.randint(1, 200),
            )
            for _ in range(rng.randint(0, 100))
        ]

        occupied: list[Rect] | OccupiedIndex

        if indexed:
            occupied = OccupiedIndex()

            for rect in rectangles:
                occupied.append(rect)
        else:
            occupied = rectangles

        expected = [
            (x, y)
            for y in range(
                bounds.y, bounds.bottom - height + 1, height + gap
            )
            for x in range(
                bounds.x, bounds.right - width + 1, width + gap
            )
            if not any(
                Rect(x, y, width, height).intersects(other, gap)
                for other in rectangles
            )
        ]

        actual = list(
            _free_grid_positions(
                width, height, bounds, occupied, gap
            )
        )

        assert actual == expected


@pytest.mark.parametrize("columns", [63, 64, 65, 127, 128, 129, 1024])
def test_wide_bitmask(columns: int) -> None:
    bounds = Rect(-100, -10, columns, 1)

    occupied = [
        Rect(-100 + i, -10, 1, 1)
        for i in range(0, columns, 2)
    ]

    expected = [
        (-100 + i, -10)
        for i in range(1, columns, 2)
    ]

    assert list(
        _free_grid_positions(1, 1, bounds, occupied, 0)
    ) == expected


@pytest.mark.parametrize("gap", [0, 1, 12])
def test_fully_occupied_grid(gap: int) -> None:
    bounds = Rect(-1920, -1080, 3840, 2160)

    assert list(
        _free_grid_positions(
            160, 58, bounds, [bounds], gap
        )
    ) == []


@pytest.mark.parametrize("width,height", [(101, 100), (100, 101)])
def test_oversized_grid(width: int, height: int) -> None:
    bounds = Rect(0, 0, 100, 100)

    assert list(
        _free_grid_positions(width, height, bounds, [], 0)
    ) == []
