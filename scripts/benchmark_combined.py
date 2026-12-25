from dataclasses import asdict
from threading import Thread
from time import perf_counter, perf_counter_ns, sleep

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from scripts.benchmark_overlay import MeasuredScenarioOverlay
from scripts.benchmark_rendering import MeasuredRenderManager
from src.core.events import Macro
from src.core.monitor_geometry import MonitorGeometry
from src.core.playback_cancellation import PlaybackCancellation
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
from src.core.player import MacroPlayer, PlaybackProgress
from src.rendering.manager import RenderMode
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.ui.playback_visualization_sync import (
    PLAYBACK_POLL_INTERVAL_MS,
    PlaybackVisualizationSync,
)


class MeasuredVisualizationSync(PlaybackVisualizationSync):
    def __init__(self, overlay: MeasuredScenarioOverlay) -> None:
        super().__init__(overlay)
        self.overlay = overlay

    def refresh(self, macro: Macro, progress: int = -1) -> None:
        started = perf_counter_ns()
        try:
            super().refresh(macro, progress)
        finally:
            self.overlay._record_operation("sync_refresh", started)

    def update(
        self,
        original: Macro,
        cycle_macro: Macro | None,
        snapshot: PlaybackProgress,
    ) -> None:
        started = perf_counter_ns()
        try:
            super().update(original, cycle_macro, snapshot)
        finally:
            self.overlay._record_operation("sync_update", started)


class CombinedPlayback:
    def __init__(
        self,
        app: QApplication,
        width: int,
        height: int,
        render_mode: RenderMode,
    ) -> None:
        self.app = app
        self.manager = MeasuredRenderManager(mode=render_mode)
        self.dispatcher = MultiRenderDispatcher(self.manager)
        self.overlay = MeasuredScenarioOverlay()
        self.overlay.resize(width, height)
        self.overlay.set_monitor(
            MonitorGeometry(
                "Benchmark", 0, 0, width, height, primary=True
            )
        )
        self.overlay.attach_dispatcher(self.dispatcher)
        self.sync = MeasuredVisualizationSync(self.overlay)

    def run(
        self,
        player: MacroPlayer,
        macro: Macro,
        mode: PlaybackMode,
        parameters: PlaybackParameters,
    ) -> dict[str, object]:
        cancel = PlaybackCancellation()
        errors: list[Exception] = []
        polls = 0
        live_polls = 0
        poll_times: list[float] = []

        self.overlay.reset_measurements()
        first_request = len(self.manager.samples())

        playback_elapsed = 0.0

        def play() -> None:
            nonlocal playback_elapsed
            playback_started = perf_counter()
            try:
                player.play(
                    macro,
                    cancel=cancel,
                    mode=mode,
                    parameters=parameters,
                )
            except Exception as error:
                errors.append(error)
            finally:
                playback_elapsed = perf_counter() - playback_started

        def poll() -> None:
            nonlocal polls, live_polls

            started = perf_counter()
            started_ns = perf_counter_ns()

            try:
                actual, progress = player.cycle_snapshot()
                self.sync.update(macro, actual, progress)
                polls += 1

                if player.is_playing:
                    live_polls += 1

            except Exception as error:
                errors.append(error)
                cancel.set()

            finally:
                self.overlay._record_operation("gui_poll", started_ns)
                poll_times.append(
                    (perf_counter() - started) * 1000
                )

        timer = QTimer()
        timer.setInterval(PLAYBACK_POLL_INTERVAL_MS)
        timer.timeout.connect(poll)

        worker = Thread(target=play, daemon=True)

        started = perf_counter()
        deadline = started + macro.duration * 1.01 + 120

        try:
            self.sync.refresh(macro)
            self.overlay.show()

            timer.start()
            worker.start()

            while worker.is_alive():
                self.app.processEvents()

                if errors:
                    raise errors[0]

                if perf_counter() >= deadline:
                    raise TimeoutError("Playback timeout")

                sleep(0.001)

            worker.join()

            timer.stop()
            poll()

            if errors:
                raise errors[0]

            actual, progress = player.cycle_snapshot()

            if actual is None:
                raise RuntimeError("Playback scenario missing")

            deadline = perf_counter() + 120

            while True:
                self.app.processEvents()

                if (
                    self.overlay.has_current_frame()
                    and self.overlay._completed_index
                    == progress.event_index
                ):
                    break

                if perf_counter() >= deadline:
                    last = (
                        self.overlay.paint_samples[-1]
                        if self.overlay.paint_samples else None
                    )
                    print({
                        "expected_progress": progress.event_index,
                        "overlay_progress": self.overlay._completed_index,
                        "scenario_generation": self.overlay.scenario_generation,
                        "trajectory_ready": self.overlay._trajectory_background is not None,
                        "background_ready": self.overlay._background is not None,
                        "last_paint": asdict(last) if last is not None else None,
                        "visible_rows": len(self.overlay._rows),
                        "row_states": self.overlay._row_states,
                    }, flush=True)
                    raise TimeoutError("Final overlay frame missing")

                sleep(0.001)

            samples = self.manager.samples()[first_request:]

            if any(sample.error for sample in samples):
                raise RuntimeError("Render request failed")

            return {
                "playback_seconds": round(playback_elapsed, 6),
                "combined_seconds": round(
                    perf_counter() - started, 6
                ),
                "polls": polls,
                "live_polls": live_polls,
                "poll_times_ms": poll_times,
                "final_progress": progress.event_index,
                "operation_samples": [
                    asdict(sample)
                    for sample in self.overlay.operation_samples
                ],
                "paint_samples": [
                    asdict(sample)
                    for sample in self.overlay.paint_samples
                ],
                "delivery_samples": [
                    asdict(sample)
                    for sample in self.overlay.delivery_samples
                ],
                "render_samples": [
                    asdict(sample) for sample in samples
                ],
            }

        finally:
            timer.stop()
            cancel.set()

            if worker.ident is not None:
                worker.join(timeout=5)

            if worker.is_alive():
                raise RuntimeError("Playback worker did not stop")

    def close(self) -> None:
        self.overlay.detach_dispatcher()
        self.overlay.close()

        if not self.dispatcher.close(10):
            raise RuntimeError("Dispatcher shutdown failed")

        self.overlay.deleteLater()
        self.app.processEvents()
