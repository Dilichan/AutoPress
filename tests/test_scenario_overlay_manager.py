from pytestqt.qtbot import QtBot

from src.core.scenario import Scenario, ScenarioAction
from src.ui.scenario_overlay_manager import ScenarioOverlayManager


def make_scenario() -> Scenario:
    return Scenario(
        duration=2,
        trajectory=[(100, 100), (300, 300)],
        actions=[
            ScenarioAction(1, 0, 0, "A", (100, 100)),
            ScenarioAction(2, 1, 1, "B", (300, 300)),
        ],
    )


def test_manager_show_hide(qtbot: QtBot) -> None:
    manager = ScenarioOverlayManager()

    try:
        manager.set_scenario(make_scenario())
        manager.show()

        assert manager.isVisible()
        assert manager._windows

        manager.hide()

        assert not manager.isVisible()
        assert manager._windows == []
    finally:
        manager.close()


def test_manager_preserves_progress(qtbot: QtBot) -> None:
    manager = ScenarioOverlayManager()

    try:
        manager.set_scenario(make_scenario())
        manager.show()
        manager.set_progress(1)

        manager.rebuild()

        assert manager._windows
        assert manager._progress == 1
        assert all(window._completed_index == 1 for window in manager._windows)
    finally:
        manager.close()


def test_manager_refresh_timer(qtbot: QtBot) -> None:
    manager = ScenarioOverlayManager()

    try:
        manager.set_scenario(make_scenario())
        manager.show()

        manager._schedule_refresh()

        assert manager._refresh_timer.isActive()

        qtbot.waitUntil(
            lambda: not manager._refresh_timer.isActive(),
            timeout=3000,
        )

        assert manager._windows
        assert manager.isVisible()
    finally:
        manager.close()


def test_hidden_manager_does_not_refresh(qtbot: QtBot) -> None:
    manager = ScenarioOverlayManager()

    try:
        manager.set_scenario(make_scenario())
        manager._schedule_refresh()

        assert not manager._refresh_timer.isActive()
        assert manager._windows == []
    finally:
        manager.close()


def test_manager_close_is_idempotent(qtbot: QtBot) -> None:
    manager = ScenarioOverlayManager()

    try:
        manager.set_scenario(make_scenario())
        manager.show()
        manager._schedule_refresh()

        manager.close()
        manager.close()

        assert not manager.isVisible()
        assert not manager._refresh_timer.isActive()
        assert manager._windows == []
        assert manager._scenario is None
    finally:
        manager.close()
