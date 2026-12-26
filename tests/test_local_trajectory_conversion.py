from random import Random

import pytest
from pytestqt.qtbot import QtBot

from src.core.monitor_geometry import MonitorGeometry
from src.core.scenario import Scenario
from src.ui.scenario_overlay import ScenarioOverlay


@pytest.mark.parametrize(
    "scale",
    [1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0],
)
@pytest.mark.parametrize(
    "origin",
    [(0, 0), (-1920, 0), (0, -1080), (-3840, -2160)],
)
def test_direct_coordinate_equivalence(
    qtbot: QtBot,
    scale: float,
    origin: tuple[int, int],
) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)

    overlay.set_monitor(
        MonitorGeometry(
            "Test",
            origin[0],
            origin[1],
            3840,
            2160,
            scale,
        )
    )

    rng = Random(42)
    points = [
        (rng.randint(-8000, 8000), rng.randint(-4000, 4000))
        for _ in range(1000)
    ]

    overlay.set_scenario(
        Scenario(duration=1, trajectory=points.copy())
    )

    expected = tuple(
        (point.x(), point.y())
        for point in map(overlay.local_point, points)
    )

    assert tuple(overlay._iter_local_trajectory()) == expected

    assert overlay._prepare_local_trajectory() == [
        (round(x), round(y)) for x, y in expected
    ]

    assert overlay._scenario is not None
    assert overlay._scenario.trajectory == points


@pytest.mark.parametrize("origin", [(0, 0), (-800, -600), (500, 300)])
def test_conversion_without_monitor(
    qtbot: QtBot,
    origin: tuple[int, int],
) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)
    overlay.move(*origin)

    points = [(-100, -100), (0, 0), (100, 100), (3840, 2160)]

    overlay.set_scenario(
        Scenario(duration=1, trajectory=points)
    )

    expected = tuple(
        (point.x(), point.y())
        for point in map(overlay.local_point, points)
    )

    assert tuple(overlay._iter_local_trajectory()) == expected
    assert overlay._prepare_local_trajectory() == [
        (round(x), round(y)) for x, y in expected
    ]


def test_empty_coordinate_conversion(qtbot: QtBot) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)

    assert tuple(overlay._iter_local_trajectory()) == ()
    assert overlay._prepare_local_trajectory() == []

    overlay.set_scenario(Scenario(duration=0))

    assert tuple(overlay._iter_local_trajectory()) == ()
    assert overlay._prepare_local_trajectory() == []


def test_coordinate_conversion_after_monitor_change(
    qtbot: QtBot,
) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)

    overlay.set_scenario(
        Scenario(duration=1, trajectory=[(300, 450)])
    )

    overlay.set_monitor(
        MonitorGeometry("First", 0, 0, 1920, 1080, 1.5)
    )

    assert tuple(overlay._iter_local_trajectory()) == (
        (200.0, 300.0),
    )

    overlay.set_monitor(
        MonitorGeometry("Second", -1920, 0, 1920, 1080, 2.0)
    )

    assert tuple(overlay._iter_local_trajectory()) == (
        (1110.0, 225.0),
    )
