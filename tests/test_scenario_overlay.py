from pytestqt.qtbot import QtBot

from src.core.scenario import Scenario, ScenarioAction
from src.ui.scenario_overlay import ScenarioOverlay


def create_overlay(qtbot: QtBot) -> ScenarioOverlay:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)
    overlay.resize(800, 600)

    overlay.set_scenario(
        Scenario(
            duration=1,
            trajectory=[(100, 100), (300, 300)],
            actions=[
                ScenarioAction(1, 0, 0.1, "A", None),
            ],
        )
    )

    return overlay


def test_progress_preserves_cache(qtbot: QtBot) -> None:
    overlay = create_overlay(qtbot)
    overlay._ensure_cache()

    background = overlay._background

    assert background is not None

    overlay.set_progress(0)
    overlay._ensure_cache()

    assert overlay._background is background


def test_resize_rebuilds_cache(qtbot: QtBot) -> None:
    overlay = create_overlay(qtbot)
    overlay._ensure_cache()

    background = overlay._background

    overlay.resize(1000, 700)
    overlay._ensure_cache()

    assert overlay._background is not background


def test_new_scenario_invalidates_cache(qtbot: QtBot) -> None:
    overlay = create_overlay(qtbot)
    overlay._ensure_cache()

    overlay.set_scenario(Scenario(duration=0))

    assert overlay._background is None
    assert not overlay._rows
    assert overlay._completed_index == -1


def test_reset_progress_preserves_cache(qtbot: QtBot) -> None:
    overlay = create_overlay(qtbot)
    overlay._ensure_cache()

    background = overlay._background

    overlay.set_progress(10)
    overlay.reset_progress()
    overlay._ensure_cache()

    assert overlay._completed_index == -1
    assert overlay._background is background
