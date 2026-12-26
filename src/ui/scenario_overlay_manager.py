import logging

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QApplication

from src.backends.monitors import enumerate_monitors
from src.core.scenario import Scenario
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.ui.monitor_adapter import match_monitor
from src.ui.scenario_overlay import ScenarioOverlay

logger = logging.getLogger("autopress")


class ScenarioOverlayManager(QObject):
    def __init__(self) -> None:
        super().__init__()

        self._windows: list[ScenarioOverlay] = []
        self._scenario: Scenario | None = None
        self._progress = -1
        self._visible = False
        self._closed = False

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(250)
        self._refresh_timer.timeout.connect(self._refresh_displays)

        app = QApplication.instance()

        if not isinstance(app, QApplication):
            raise RuntimeError("QApplication is required")

        self._app: QApplication = app

        self._app.screenAdded.connect(self._screen_added)
        self._app.screenRemoved.connect(self._screen_removed)
        self._app.primaryScreenChanged.connect(self._schedule_refresh)

        for screen in self._app.screens():
            self._watch_screen(screen)

        self._dispatcher = MultiRenderDispatcher()

    def _watch_screen(self, screen: QScreen) -> None:
        screen.geometryChanged.connect(self._schedule_refresh)
        screen.logicalDotsPerInchChanged.connect(self._schedule_refresh)
        screen.physicalDotsPerInchChanged.connect(self._schedule_refresh)

    def _unwatch_screen(self, screen: QScreen) -> None:
        screen.geometryChanged.disconnect(self._schedule_refresh)
        screen.logicalDotsPerInchChanged.disconnect(self._schedule_refresh)
        screen.physicalDotsPerInchChanged.disconnect(self._schedule_refresh)

    def _screen_added(self, screen: QScreen) -> None:
        self._watch_screen(screen)
        self._schedule_refresh()

    def _screen_removed(self, screen: QScreen) -> None:
        self._unwatch_screen(screen)
        self._schedule_refresh()

    def _schedule_refresh(self, *args: object) -> None:
        if not self._closed and self._visible:
            self._refresh_timer.start()

    def _refresh_displays(self) -> None:
        if self._closed or not self._visible:
            return

        logger.info("Display configuration changed")

        try:
            self.rebuild()
        except Exception:
            logger.exception("Failed to refresh scenario displays")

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

        if self._closed or not self._visible or self._scenario is None:
            return

        try:
            monitors = enumerate_monitors()

            for screen in QApplication.screens():
                try:
                    monitor = match_monitor(screen, monitors)
                except RuntimeError:
                    logger.exception("Monitor matching failed: %s", screen.name())
                    continue

                window = ScenarioOverlay()
                self._windows.append(window)
                window.attach_dispatcher(self._dispatcher)

                window.winId()
                handle = window.windowHandle()

                if handle is not None:
                    handle.setScreen(screen)

                window.setGeometry(screen.geometry())
                window.set_monitor(monitor)
                window.set_scenario(self._scenario)
                window.set_progress(self._progress)
                window.show()

                logger.info("Scenario display: %s", monitor)

        except Exception:
            self._destroy_windows()
            raise

    def show(self) -> None:
        if self._closed or self._scenario is None:
            return

        self._visible = True

        if not self._windows:
            self.rebuild()

    def hide(self) -> None:
        self._visible = False
        self._refresh_timer.stop()
        self._destroy_windows()

    def _destroy_windows(self) -> None:
        for window in self._windows:
            window.hide()
            window.detach_dispatcher()
            window.close()
            window.deleteLater()

        self._windows.clear()

    def close(self) -> None:
        if self._closed:
            return

        self._closed = True
        self.hide()
        self._scenario = None

        if not self._dispatcher.close(timeout=5.0):
            error = self._dispatcher.shutdown_error

            if error is not None:
                logger.error("Render dispatcher shutdown failed: %s", error)
            else:
                logger.error("Render dispatcher shutdown timeout")
        else:
            logger.info("Render dispatcher stopped")

        self._app.screenAdded.disconnect(self._screen_added)
        self._app.screenRemoved.disconnect(self._screen_removed)
        self._app.primaryScreenChanged.disconnect(self._schedule_refresh)

        for screen in self._app.screens():
            self._unwatch_screen(screen)
