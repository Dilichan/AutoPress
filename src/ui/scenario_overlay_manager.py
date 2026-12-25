from PySide6.QtWidgets import QApplication

from src.backends.monitors import enumerate_monitors
from src.core.scenario import Scenario
from src.ui.monitor_adapter import match_monitor
from src.ui.scenario_overlay import ScenarioOverlay


class ScenarioOverlayManager:
    def __init__(self) -> None:
        self._windows: list[ScenarioOverlay] = []
        self._scenario: Scenario | None = None
        self._progress = -1
        self._visible = False

    def set_scenario(self, scenario: Scenario) -> None:
        self._scenario = scenario
        self._progress = -1

        for window in self._windows:
            window.set_scenario(scenario)

    def set_progress(self, event_index: int) -> None:
        self._progress = event_index

        for window in self._windows:
            window.set_progress(event_index)

    def isVisible(self) -> bool:
        return self._visible

    def rebuild(self) -> None:
        self._destroy_windows()

        if not self._visible or self._scenario is None:
            return

        monitors = enumerate_monitors()

        try:
            for screen in QApplication.screens():
                monitor = match_monitor(screen, monitors)

                window = ScenarioOverlay()
                self._windows.append(window)

                window.winId()

                handle = window.windowHandle()

                if handle is not None:
                    handle.setScreen(screen)

                window.setGeometry(screen.geometry())
                window.set_monitor(monitor)
                window.set_scenario(self._scenario)
                window.set_progress(self._progress)
                window.show()

        except Exception:
            self.hide()
            raise

    def show(self) -> None:
        if self._scenario is None:
            return

        self._visible = True

        if not self._windows:
            self.rebuild()

    def hide(self) -> None:
        self._visible = False
        self._destroy_windows()

    def _destroy_windows(self) -> None:
        for window in self._windows:
            window.hide()
            window.close()
            window.deleteLater()

        self._windows.clear()

    def close(self) -> None:
        self.hide()
        self._scenario = None
