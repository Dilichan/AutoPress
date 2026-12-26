from random import Random

import pytest

from src.core import scenario_geometry as current
from tests.reference import scenario_geometry_baseline as baseline


@pytest.mark.parametrize(
    "resolution",
    [(1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)],
)
@pytest.mark.parametrize("seed", [42, 43, 44, 45, 46])
@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize("avoid_trajectory", [False, True])
def test_sequential_placement_equivalence(
    resolution: tuple[int, int],
    seed: int,
    indexed: bool,
    avoid_trajectory: bool,
) -> None:
    rng = Random(seed)
    width, height = resolution

    origin_x = -width if seed % 2 == 0 else 0
    origin_y = -height if seed % 3 == 0 else 0

    old_bounds = baseline.Rect(origin_x, origin_y, width, height)
    new_bounds = current.Rect(origin_x, origin_y, width, height)

    old_occupied: list[baseline.Rect] | baseline.OccupiedIndex
    new_occupied: list[current.Rect] | current.OccupiedIndex

    old_occupied = baseline.OccupiedIndex() if indexed else []
    new_occupied = current.OccupiedIndex() if indexed else []

    trajectory = [
        (
            rng.randrange(origin_x, origin_x + width),
            rng.randrange(origin_y, origin_y + height),
        )
        for _ in range(100)
    ]

    old_trajectory = baseline.TrajectoryIndex(trajectory)
    new_trajectory = current.TrajectoryIndex(trajectory)

    for iteration in range(200):
        anchor = (
            rng.randrange(origin_x, origin_x + width),
            rng.randrange(origin_y, origin_y + height),
        )

        label_width = rng.randint(160, 320)
        label_height = rng.choice([58, 82, 106, 130, 154])

        if avoid_trajectory:
            old = baseline.place_label_avoiding_trajectory(
                anchor, label_width, label_height,
                old_bounds, old_occupied, old_trajectory,
            )
            new = current.place_label_avoiding_trajectory(
                anchor, label_width, label_height,
                new_bounds, new_occupied, new_trajectory,
            )
        else:
            old = baseline.place_label(
                anchor, label_width, label_height,
                old_bounds, old_occupied,
            )
            new = current.place_label(
                anchor, label_width, label_height,
                new_bounds, new_occupied,
            )

        context = (resolution, seed, indexed, avoid_trajectory, iteration)

        if old is None:
            assert new is None, context
            continue

        assert new is not None, context
        assert (new.x, new.y, new.width, new.height) == (
            old.x, old.y, old.width, old.height,
        ), context

        old_occupied.append(old)
        new_occupied.append(new)


@pytest.mark.parametrize("gap", [0, 1, 6, 12])
@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize("avoid_trajectory", [False, True])
def test_exhaustive_small_layout_equivalence(
    gap: int,
    indexed: bool,
    avoid_trajectory: bool,
) -> None:
    bounds = current.Rect(-60, -40, 120, 80)
    old_bounds = baseline.Rect(-60, -40, 120, 80)

    layouts = [
        [],
        [(-10, -10, 20, 20)],
        [(-60, -10, 120, 20)],
        [(-10, -40, 20, 80)],
        [(-60, -40, 120, 80)],
        [(-60, -40, 40, 80), (20, -40, 40, 80)],
    ]

    trajectory = [(-60, -40), (60, 40), (-60, 40)]

    for layout in layouts:
        occupied: list[current.Rect] | current.OccupiedIndex
        old_occupied: list[baseline.Rect] | baseline.OccupiedIndex

        occupied = current.OccupiedIndex() if indexed else []
        old_occupied = baseline.OccupiedIndex() if indexed else []

        for rect in layout:
            occupied.append(current.Rect(*rect))
            old_occupied.append(baseline.Rect(*rect))

        for x in range(-60, 61, 10):
            for y in range(-40, 41, 10):
                for width, height in [(20, 20), (40, 20), (20, 40), (120, 80)]:
                    anchor = (x, y)

                    if avoid_trajectory:
                        old = baseline.place_label_avoiding_trajectory(
                            anchor, width, height, old_bounds,
                            old_occupied, trajectory, gap=gap,
                        )
                        new = current.place_label_avoiding_trajectory(
                            anchor, width, height, bounds,
                            occupied, trajectory, gap=gap,
                        )
                    else:
                        old = baseline.place_label(
                            anchor, width, height,
                            old_bounds, old_occupied, gap=gap,
                        )
                        new = current.place_label(
                            anchor, width, height,
                            bounds, occupied, gap=gap,
                        )

                    context = (layout, anchor, width, height, gap)

                    if old is None:
                        assert new is None, context
                    else:
                        assert new is not None, context
                        assert (new.x, new.y, new.width, new.height) == (
                            old.x, old.y, old.width, old.height,
                        ), context
