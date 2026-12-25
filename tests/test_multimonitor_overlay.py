from pytestqt.qtbot import QtBot

from src.core.monitor_geometry import MonitorGeometry
from src.core.scenario import Scenario, ScenarioAction
from src.ui.scenario_overlay import ScenarioOverlay


def test_actions_on_monitor_boundary(qtbot: QtBot) -> None:
    left = ScenarioOverlay()
    right = ScenarioOverlay()

    qtbot.addWidget(left)
    qtbot.addWidget(right)

    left.set_monitor(MonitorGeometry("Left", -1920, 0, 1920, 1080))
    right.set_monitor(MonitorGeometry("Right", 0, 0, 2560, 1440, primary=True))

    scenario = Scenario(
        duration=3,
        actions=[
            ScenarioAction(1, 0, 0, "A", (-5, 100)),
            ScenarioAction(2, 1, 1, "B", (5, 100)),
            ScenarioAction(3, 2, 2, "C", (-5, 100)),
        ],
    )

    left.set_scenario(scenario)
    right.set_scenario(scenario)

    assert len(left._groups) == 2
    assert len(right._groups) == 1

    assert left._groups[0].actions[0].number == 1
    assert left._groups[1].actions[0].number == 3
    assert right._groups[0].actions[0].number == 2


def test_keyboard_actions_only_on_primary(qtbot: QtBot) -> None:
    primary = ScenarioOverlay()
    secondary = ScenarioOverlay()

    qtbot.addWidget(primary)
    qtbot.addWidget(secondary)

    primary.set_monitor(MonitorGeometry("Primary", 0, 0, 2560, 1440, primary=True))
    secondary.set_monitor(MonitorGeometry("Secondary", -1920, 0, 1920, 1080))

    scenario = Scenario(
        duration=1,
        actions=[
            ScenarioAction(1, 0, 0, "Ctrl+A", None),
        ],
    )

    primary.set_scenario(scenario)
    secondary.set_scenario(scenario)

    assert len(primary._groups) == 1
    assert secondary._groups == []


def test_overlay_dpi_mapping(qtbot: QtBot) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)

    overlay.set_monitor(MonitorGeometry("Scaled", -1920, 0, 1920, 1080, 1.5))

    point = overlay.local_point((-1620, 450))

    assert point.x() == 200
    assert point.y() == 300


def test_monitor_change_regroups_actions(qtbot: QtBot) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)

    scenario = Scenario(
        duration=2,
        actions=[
            ScenarioAction(1, 0, 0, "A", (-100, 100)),
            ScenarioAction(2, 1, 1, "B", (100, 100)),
        ],
    )

    overlay.set_scenario(scenario)

    overlay.set_monitor(MonitorGeometry("Left", -1920, 0, 1920, 1080))

    assert overlay._groups[0].actions[0].number == 1

    overlay.set_monitor(MonitorGeometry("Right", 0, 0, 2560, 1440))

    assert len(overlay._groups) == 1
    assert overlay._groups[0].actions[0].number == 2
