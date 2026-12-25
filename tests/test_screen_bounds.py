import pytest

from src.core.screen_bounds import ScreenBounds


def test_screen_bounds() -> None:
    bounds = ScreenBounds(0, 0, 2560, 1440)

    assert bounds.right == 2559
    assert bounds.bottom == 1439
    assert bounds.contains(100, 200)
    assert not bounds.contains(2560, 1440)


def test_clamp_coordinates() -> None:
    bounds = ScreenBounds(0, 0, 2560, 1440)

    assert bounds.clamp(-5, -5) == (0, 0)
    assert bounds.clamp(2565, 1445) == (2559, 1439)
    assert bounds.clamp(100, 200) == (100, 200)


def test_negative_monitor_coordinates() -> None:
    bounds = ScreenBounds(-1920, -1080, 4480, 2520)

    assert bounds.contains(-1000, -500)
    assert bounds.clamp(-1925, -1085) == (-1920, -1080)
    assert bounds.clamp(2565, 1445) == (2559, 1439)


@pytest.mark.parametrize(
    ("width", "height"),
    [(0, 100), (100, 0), (-1, 100), (100, -1)],
)
def test_invalid_screen_bounds(width: int, height: int) -> None:
    with pytest.raises(ValueError):
        ScreenBounds(0, 0, width, height)
