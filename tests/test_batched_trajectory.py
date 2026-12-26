import pytest
from pytestqt.qtbot import QtBot

from src.core.monitor_geometry import MonitorGeometry
from src.core.scenario import Scenario
from src.ui.scenario_overlay import ScenarioOverlay


@pytest.mark.parametrize(
    "point_count",
    [0, 1, 2, 127, 128, 129, 130, 256, 257, 258, 1000],
)
def test_batched_trajectory(qtbot: QtBot, point_count: int) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)
    overlay.resize(800, 600)
    overlay.set_monitor(
        MonitorGeometry("Test", 0, 0, 800, 600, primary=True)
    )

    points = [
        (50 + i % 700, 50 + (i * 3) % 500)
        for i in range(point_count)
    ]

    scenario = Scenario(duration=1, trajectory=points.copy())
    overlay.set_scenario(scenario)
    overlay._ensure_cache()

    assert overlay._background is not None
    assert not overlay._background.isNull()
    assert scenario.trajectory == points

    background = overlay._background
    overlay.set_progress(10)
    overlay._ensure_cache()

    assert overlay._background is background


def test_batched_negative_coordinates(qtbot: QtBot) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)
    overlay.resize(800, 600)
    overlay.set_monitor(
        MonitorGeometry("Test", -800, -600, 800, 600, primary=True)
    )

    points = [
        (-750 + i % 700, -550 + (i * 3) % 500)
        for i in range(300)
    ]

    scenario = Scenario(duration=1, trajectory=points.copy())
    overlay.set_scenario(scenario)
    overlay._ensure_cache()

    assert overlay._background is not None
    assert not overlay._background.isNull()
    assert scenario.trajectory == points
