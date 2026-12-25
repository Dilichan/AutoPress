from collections.abc import Sequence
from dataclasses import dataclass
from time import monotonic, perf_counter_ns, sleep
from typing import cast

from PySide6.QtCore import QRect
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QApplication

from src.core.scenario import Scenario
from src.ui.scenario_overlay import ScenarioOverlay


@dataclass(frozen=True, slots=True)
class OperationSample:
    operation: str
    started_ns: int
    finished_ns: int
    generation: int


@dataclass(frozen=True, slots=True)
class PaintSample:
    elapsed_ms: float
    region_pixels: int
    window_pixels: int
    region_rectangles: int
    trajectory_ready: bool
    scenario_generation: int
    progress_index: int
    row_states: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class DeliverySample:
    elapsed_ms: float
    delivered: bool


class MeasuredScenarioOverlay(ScenarioOverlay):
    def __init__(self) -> None:
        super().__init__()
        self.paint_samples: list[PaintSample] = []
        self.delivery_samples: list[DeliverySample] = []
        self.scenario_generation = 0
        self.operation_samples: list[OperationSample] = []

    def set_scenario(self, scenario: Scenario) -> None:
        self.scenario_generation += 1
        started = perf_counter_ns()
        try:
            super().set_scenario(scenario)
        finally:
            self._record_operation("set_scenario", started)

    def set_progress(self, event_index: int) -> None:
        started = perf_counter_ns()
        try:
            super().set_progress(event_index)
        finally:
            self._record_operation("set_progress", started)

    def _record_operation(
        self, operation: str, started: int
    ) -> None:
        self.operation_samples.append(
            OperationSample(
                operation,
                started,
                perf_counter_ns(),
                self.scenario_generation,
            )
        )

    def _ensure_cache(self) -> None:
        started = perf_counter_ns()
        try:
            super()._ensure_cache()
        finally:
            self._record_operation("ensure_cache", started)

    def _rebuild_groups(self) -> None:
        started = perf_counter_ns()
        try:
            super()._rebuild_groups()
        finally:
            self._record_operation("rebuild_groups", started)

    def _submit_trajectory(self, ratio: float) -> None:
        started = perf_counter_ns()
        try:
            super()._submit_trajectory(ratio)
        finally:
            self._record_operation("submit_trajectory", started)

    def _draw_groups(self, painter: QPainter) -> None:
        started = perf_counter_ns()
        try:
            super()._draw_groups(painter)
        finally:
            self._record_operation("draw_groups", started)

    def _draw_markers(self, painter: QPainter) -> None:
        started = perf_counter_ns()
        try:
            super()._draw_markers(painter)
        finally:
            self._record_operation("draw_markers", started)

    def _draw_progress(self, painter: QPainter) -> None:
        started = perf_counter_ns()
        try:
            super()._draw_progress(painter)
        finally:
            self._record_operation("draw_progress", started)

    def has_current_frame(self) -> bool:
        return (
            self._trajectory_background is not None
            and self._background is not None
            and bool(self.paint_samples)
            and self.paint_samples[-1].trajectory_ready
            and self.paint_samples[-1].scenario_generation
            == self.scenario_generation
            and self.paint_samples[-1].row_states
            == tuple(self._row_states)
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        region = event.region()
        area = sum(
            rect.width() * rect.height()
            for rect in cast(Sequence[QRect], region)
        )

        started = perf_counter_ns()

        super().paintEvent(event)
        self._record_operation("paint_event", started)

        elapsed = (perf_counter_ns() - started) / 1e6

        self.paint_samples.append(
            PaintSample(
                elapsed_ms=elapsed,
                region_pixels=area,
                window_pixels=self.width() * self.height(),
                region_rectangles=region.rectCount(),
                trajectory_ready=self._trajectory_background is not None,
                scenario_generation=self.scenario_generation,
                progress_index=self._completed_index,
                row_states=tuple(self._row_states),
            )
        )

    def _poll_trajectory(self) -> None:
        previous = self._trajectory_background
        started = perf_counter_ns()

        super()._poll_trajectory()
        self._record_operation("poll_trajectory", started)

        elapsed = (perf_counter_ns() - started) / 1e6

        current = self._trajectory_background

        self.delivery_samples.append(
            DeliverySample(
                elapsed_ms=elapsed,
                delivered=current is not None and current is not previous,
            )
        )

    def reset_measurements(self) -> None:
        self.paint_samples.clear()
        self.delivery_samples.clear()
        self.operation_samples.clear()


def wait_for_rendered_frame(
    app: QApplication,
    overlay: MeasuredScenarioOverlay,
    timeout: float = 120.0,
) -> float:
    started = perf_counter_ns()
    deadline = monotonic() + timeout
    first_sample = len(overlay.paint_samples)

    while True:
        app.processEvents()

        if (
            overlay._trajectory_background is not None
            and overlay._background is not None
            and any(
                sample.trajectory_ready
                for sample in overlay.paint_samples[first_sample:]
            )
        ):
            return (perf_counter_ns() - started) / 1e6

        if monotonic() >= deadline:
            raise TimeoutError("Completed overlay frame not received")

        sleep(0.001)
