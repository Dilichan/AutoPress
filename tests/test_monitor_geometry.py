import pytest

from src.core.monitor_geometry import MonitorGeometry, find_monitor


def test_primary_monitor() -> None:
    monitor = MonitorGeometry("Primary", 0, 0, 2560, 1440)

    assert monitor.contains((100, 100))
    assert monitor.to_local((100, 100)) == (100, 100)


def test_negative_coordinates() -> None:
    monitor = MonitorGeometry("Left", -1920, 0, 1920, 1080)

    assert monitor.contains((-1000, 500))
    assert monitor.to_local((-1000, 500)) == (920, 500)


def test_upper_monitor() -> None:
    monitor = MonitorGeometry("Top", 0, -1080, 1920, 1080)

    assert monitor.contains((500, -500))
    assert monitor.to_local((500, -500)) == (500, 580)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
def test_dpi_scaling(scale: float) -> None:
    monitor = MonitorGeometry("Display", 0, 0, 2560, 1440, scale)

    assert monitor.to_local((600, 300)) == (600 / scale, 300 / scale)
    assert monitor.logical_width == round(2560 / scale)
    assert monitor.logical_height == round(1440 / scale)


def test_monitor_boundaries() -> None:
    left = MonitorGeometry("Left", -1920, 0, 1920, 1080)
    right = MonitorGeometry("Right", 0, 0, 2560, 1440)

    assert find_monitor((-1, 100), [left, right]) == left
    assert find_monitor((0, 100), [left, right]) == right


def test_keyboard_only_scenario() -> None:
    left = MonitorGeometry("Left", -1920, 0, 1920, 1080)
    primary = MonitorGeometry("Primary", 0, 0, 2560, 1440, primary=True)

    assert find_monitor(None, [left, primary]) == primary


def test_outside_monitors() -> None:
    monitor = MonitorGeometry("Primary", 0, 0, 2560, 1440)

    assert find_monitor((3000, 2000), [monitor]) is None


def test_no_monitors() -> None:
    assert find_monitor(None, []) is None
    assert find_monitor((0, 0), []) is None


def test_invalid_dimensions() -> None:
    with pytest.raises(ValueError):
        MonitorGeometry("Invalid", 0, 0, 0, 1080)


def test_invalid_scale() -> None:
    with pytest.raises(ValueError):
        MonitorGeometry("Invalid", 0, 0, 1920, 1080, 0)
