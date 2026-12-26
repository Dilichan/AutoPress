from collections.abc import Sequence
from typing import cast

from PySide6.QtCore import QRect
from PySide6.QtGui import QRegion
from pytestqt.qtbot import QtBot

from scripts.benchmark_overlay import MeasuredScenarioOverlay
from scripts.benchmark_rendering import MeasuredRenderManager
from src.core.monitor_geometry import MonitorGeometry
from src.core.scenario import Scenario, ScenarioAction
from src.rendering.client import GpuClient
from src.rendering.manager import RenderMode
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.rendering.protocol import RenderRequest, RenderResponse


def test_region_area() -> None:
    region = QRegion(QRect(0, 0, 100, 100)).united(
        QRegion(QRect(200, 0, 50, 50))
    )

    assert sum(
        rect.width() * rect.height()
        for rect in cast(Sequence[QRect], region)
    ) == 12500


def test_production_overlay_measurements(qtbot: QtBot) -> None:
    manager = MeasuredRenderManager(mode=RenderMode.CPU)
    dispatcher = MultiRenderDispatcher(manager)

    overlay = MeasuredScenarioOverlay()
    qtbot.addWidget(overlay)

    try:
        overlay.resize(800, 600)
        overlay.set_monitor(
            MonitorGeometry("Benchmark", 0, 0, 800, 600, primary=True)
        )
        overlay.attach_dispatcher(dispatcher)

        overlay.set_scenario(
            Scenario(
                duration=1,
                trajectory=[
                    (100, 100),
                    (500, 100),
                    (500, 400),
                ],
                actions=[
                    ScenarioAction(1, 10, 0.1, "A", (200, 200)),
                    ScenarioAction(2, 20, 0.2, "B", (400, 300)),
                ],
            )
        )

        overlay.show()

        qtbot.waitUntil(
            lambda: any(
                sample.trajectory_ready
                for sample in overlay.paint_samples
            ),
            timeout=10000,
        )

        assert len(manager.samples()) == 1
        assert manager.samples()[0].backend == "cpu"
        assert manager.samples()[0].error is None

        assert any(
            sample.delivered
            for sample in overlay.delivery_samples
        )

        trajectory = overlay._trajectory_background
        background = overlay._background

        assert trajectory is not None
        assert background is not None
        assert len(overlay._rows) == 2

        qtbot.wait(100)
        overlay.reset_measurements()

        overlay.set_progress(5)
        qtbot.wait(100)

        assert not overlay.paint_samples

        overlay.set_progress(10)

        qtbot.waitUntil(
            lambda: bool(overlay.paint_samples),
            timeout=5000,
        )

        assert any(
            0 < sample.region_pixels < sample.window_pixels
            for sample in overlay.paint_samples
        )

        assert overlay._trajectory_background is trajectory
        assert overlay._background is background
        assert len(manager.samples()) == 1

    finally:
        overlay.detach_dispatcher()
        overlay.close()
        assert dispatcher.close(10), dispatcher.shutdown_error


def test_display_rebuild_after_gpu_failure_preserves_progress(qtbot: QtBot) -> None:
    class FailingGpu(GpuClient):
        attempts = 0

        def render(self, request: RenderRequest) -> RenderResponse:
            self.attempts += 1
            raise RuntimeError("Test renderer failure")

    gpu = FailingGpu()
    manager = MeasuredRenderManager(mode=RenderMode.AUTO, gpu=gpu)
    dispatcher = MultiRenderDispatcher(manager)
    overlay = MeasuredScenarioOverlay()
    qtbot.addWidget(overlay)

    try:
        overlay.resize(800, 600)
        overlay.set_monitor(MonitorGeometry("Left", -800, -100, 800, 600))
        overlay.attach_dispatcher(dispatcher)
        overlay.set_scenario(Scenario(
            duration=1,
            trajectory=[(-700 + i // 3, -10) for i in range(1200)],
            actions=[ScenarioAction(1, 10, 0.1, "A", (-600, 120))],
        ))
        overlay.show()
        qtbot.waitUntil(overlay.has_current_frame, timeout=10000)
        overlay.set_progress(10)
        qtbot.waitUntil(overlay.has_current_frame, timeout=10000)
        assert overlay._row_states == [1]

        first = overlay._trajectory_background
        overlay.resize(640, 480)
        overlay.set_monitor(MonitorGeometry("Left", -800, -100, 800, 600, 1.25))
        qtbot.waitUntil(overlay.has_current_frame, timeout=10000)

        assert overlay._trajectory_background is not first
        assert overlay._completed_index == 10
        assert overlay._row_states == [1]
        assert gpu.attempts == 1
        assert len(manager.samples()) == 2
        assert all(s.backend == "cpu" and s.fallback_reason for s in manager.samples())
    finally:
        overlay.detach_dispatcher()
        overlay.close()
        assert dispatcher.close(10), dispatcher.shutdown_error
