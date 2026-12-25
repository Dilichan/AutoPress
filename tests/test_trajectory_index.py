from random import Random

from src.core.scenario import Point
from src.core.scenario_geometry import (
    Rect,
    TrajectoryIndex,
    intersects_trajectory,
    place_label_avoiding_trajectory,
)


def test_empty_trajectory() -> None:
    index = TrajectoryIndex([])
    assert not index.intersects(Rect(0, 0, 100, 100))


def test_single_point() -> None:
    index = TrajectoryIndex([(50, 50)])

    assert index.intersects(Rect(40, 40, 20, 20))
    assert not index.intersects(Rect(100, 100, 20, 20))


def test_negative_coordinates() -> None:
    index = TrajectoryIndex([(-200, -100), (200, -100)])

    assert index.intersects(Rect(-100, -110, 50, 20))
    assert not index.intersects(Rect(-100, 100, 50, 20))


def test_cell_boundary() -> None:
    index = TrajectoryIndex([(64, 0), (64, 200)])

    assert index.intersects(Rect(0, 50, 64, 50), padding=0)
    assert not index.intersects(Rect(0, 50, 63, 50), padding=0)


def test_padding() -> None:
    index = TrajectoryIndex([(0, 96), (300, 96)])

    assert index.intersects(Rect(100, 100, 100, 100))
    assert not index.intersects(Rect(100, 100, 100, 100), padding=0)


def test_long_segment() -> None:
    index = TrajectoryIndex([(-100000, -100000), (100000, 100000)])

    assert index.intersects(Rect(0, 0, 100, 100))
    assert not index.intersects(Rect(0, 1000, 100, 100))


def test_duplicate_points() -> None:
    index = TrajectoryIndex([(50, 50)] * 100)

    assert index.intersects(Rect(40, 40, 20, 20))
    assert not index.intersects(Rect(200, 200, 20, 20))


def test_index_matches_original_algorithm() -> None:
    rng = Random(42)

    for _ in range(20):
        trajectory: list[Point] = [
            (rng.randint(-2000, 2000), rng.randint(-2000, 2000)) for _ in range(100)
        ]

        index = TrajectoryIndex(trajectory)

        for _ in range(100):
            rect = Rect(
                rng.randint(-2500, 2500),
                rng.randint(-2500, 2500),
                rng.randint(1, 300),
                rng.randint(1, 300),
            )

            for padding in (0, 6, 20):
                assert index.intersects(rect, padding) == intersects_trajectory(
                    rect, trajectory, padding
                )


def test_index_preserves_label_placement() -> None:
    trajectory = [(0, 0), (600, 600), (800, 100)]
    index = TrajectoryIndex(trajectory)
    bounds = Rect(0, 0, 800, 600)

    for anchor in [(0, 0), (200, 200), (799, 599)]:
        original = place_label_avoiding_trajectory(anchor, 150, 100, bounds, [], trajectory)

        optimized = place_label_avoiding_trajectory(anchor, 150, 100, bounds, [], index)

        assert optimized == original
