import random

import pytest

from src.core.coordinate_normalizer import CoordinateNormalizer
from src.core.screen_bounds import ScreenBounds


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((100, 100), (100, 100)),
        ((0, 0), (0, 0)),
        ((2559, 1439), (2559, 1439)),
        ((-895, 500), (0, 500)),
        ((3463, 500), (2559, 500)),
        ((100, -501), (100, 0)),
        ((100, 1865), (100, 1439)),
        ((-100, -100), (0, 0)),
        ((2560, 1440), (2559, 1439)),
        ((10**9, 10**9), (2559, 1439)),
        ((-10**9, -10**9), (0, 0)),
    ],
)
def test_single_monitor(point, expected):
    normalizer = CoordinateNormalizer([
        ScreenBounds(0, 0, 2560, 1440),
    ])
    assert normalizer.normalize(*point) == expected


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((-1920, 0), (-1920, 0)),
        ((-1, 1079), (-1, 1079)),
        ((0, 1080), (0, 1080)),
        ((-2000, 500), (-1920, 500)),
        ((-100, 1200), (0, 1200)),
        ((-1800, 1200), (-1800, 1079)),
        ((2600, 500), (2559, 500)),
    ],
)
def test_horizontal_monitors(point, expected):
    normalizer = CoordinateNormalizer([
        ScreenBounds(0, 0, 2560, 1440),
        ScreenBounds(-1920, 0, 1920, 1080),
    ])
    assert normalizer.normalize(*point) == expected


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((100, -500), (100, -500)),
        ((100, -1500), (100, -1080)),
        ((2000, -500), (1919, -500)),
        ((2500, -100), (2500, 0)),
    ],
)
def test_vertical_monitors(point, expected):
    normalizer = CoordinateNormalizer([
        ScreenBounds(0, 0, 2560, 1440),
        ScreenBounds(0, -1080, 1920, 1080),
    ])
    assert normalizer.normalize(*point) == expected


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((105, 50), (99, 50)),
        ((115, 50), (121, 50)),
        ((110, 50), (99, 50)),
    ],
)
def test_monitor_gap(point, expected):
    normalizer = CoordinateNormalizer([
        ScreenBounds(0, 0, 100, 100),
        ScreenBounds(121, 0, 100, 100),
    ])
    assert normalizer.normalize(*point) == expected


def test_empty_monitors():
    with pytest.raises(ValueError):
        CoordinateNormalizer([])


def test_one_pixel_monitor():
    normalizer = CoordinateNormalizer([
        ScreenBounds(-5, -7, 1, 1),
    ])
    assert normalizer.normalize(100, 100) == (-5, -7)


@pytest.mark.parametrize("seed", range(10))
def test_randomized_geometry(seed):
    rng = random.Random(seed)

    monitors = [
        ScreenBounds(-1920, 0, 1920, 1080),
        ScreenBounds(0, 0, 2560, 1440),
        ScreenBounds(300, -1080, 1920, 1080),
        ScreenBounds(2700, 200, 1920, 1080),
    ]

    normalizer = CoordinateNormalizer(monitors)

    for _ in range(1000):
        x = rng.randint(-4000, 6000)
        y = rng.randint(-3000, 3000)

        nx, ny = normalizer.normalize(x, y)

        assert any(m.contains(nx, ny) for m in monitors)

        if any(m.contains(x, y) for m in monitors):
            assert (nx, ny) == (x, y)

        candidates = [m.clamp(x, y) for m in monitors]
        minimum = min(
            (x - cx) ** 2 + (y - cy) ** 2
            for cx, cy in candidates
        )

        assert (x - nx) ** 2 + (y - ny) ** 2 == minimum
        assert normalizer.normalize(nx, ny) == (nx, ny)
