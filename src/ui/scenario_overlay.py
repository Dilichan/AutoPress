import logging
from collections.abc import Iterator
from math import hypot

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QRegion,
)
from PySide6.QtWidgets import QWidget

from src.core.monitor_geometry import MonitorGeometry
from src.core.progress_index import ProgressIndex
from src.core.scenario import Scenario, ScenarioAction
from src.core.scenario_geometry import (
    OccupiedIndex,
    Rect,
    TrajectoryIndex,
    place_label_avoiding_trajectory,
)
from src.core.scenario_layout import ActionGroup, group_actions
from src.core.scenario_runs import ActionRun, compress_actions
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.rendering.protocol import MAX_POINTS, LocalRenderRequest, RenderRequest

logger = logging.getLogger("autopress")


class ScenarioOverlay(QWidget):
    def __init__(self) -> None:
        super().__init__()

        self._scenario: Scenario | None = None
        self._monitor: MonitorGeometry | None = None
        self._groups: list[ActionGroup] = []
        self._completed_index = -1
        self._row_states: list[int] = []
        self._row_regions: list[QRect] = []
        self._paint_region: QRegion | None = None
        self._progress_index: ProgressIndex | None = None
        self._trajectory_background: QPixmap | None = None
        self._background: QPixmap | None = None
        self._cache_key: tuple[int, int, int, int, float, float] | None = None
        self._rows: list[tuple[ActionRun, int, int]] = []
        self._dispatcher: MultiRenderDispatcher | None = None
        self._render_channel: int | None = None
        self._render_generation: int | None = None
        self._render_ratio = 1.0

        self._render_timer = QTimer(self)
        self._render_timer.setInterval(16)
        self._render_timer.timeout.connect(self._poll_trajectory)

        self._font = QFont("Segoe UI", 10)

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.hide()

    def attach_dispatcher(
        self,
        dispatcher: MultiRenderDispatcher,
    ) -> None:
        self.detach_dispatcher()

        channel = dispatcher.register()
        self._dispatcher = dispatcher
        self._render_channel = channel
        self.invalidate_cache()

    def detach_dispatcher(self) -> None:
        self._render_timer.stop()

        if (
            self._dispatcher is not None
            and self._render_channel is not None
        ):
            self._dispatcher.unregister(self._render_channel)

        self._dispatcher = None
        self._render_channel = None
        self._render_generation = None
        self.invalidate_cache()

    def _submit_trajectory(self, ratio: float) -> tuple[tuple[float, float], ...] | None:
        dispatcher = self._dispatcher
        channel = self._render_channel
        scenario = self._scenario

        if dispatcher is None or channel is None or scenario is None:
            return None

        points = tuple(self._iter_local_trajectory())

        request_type = LocalRenderRequest if len(points) > MAX_POINTS else RenderRequest
        request = request_type(
            request_id=channel,
            width=max(1, self.width()),
            height=max(1, self.height()),
            pixel_ratio=ratio,
            points=points,
        )

        self._render_ratio = ratio
        self._render_generation = dispatcher.submit(channel, request)
        self._render_timer.start()
        return points

    def _poll_trajectory(self) -> None:
        dispatcher = self._dispatcher
        channel = self._render_channel

        if dispatcher is None or channel is None:
            self._render_timer.stop()
            return

        completion = dispatcher.poll(channel)

        if completion is None:
            return

        if completion.generation != self._render_generation:
            return

        self._render_timer.stop()
        self._render_generation = None

        if completion.result is None:
            logger.error(
                "Trajectory rendering failed: %s",
                completion.error,
            )
            self._trajectory_background = self._render_local_trajectory(self._render_ratio)
        else:
            response = completion.result.response
            image = QImage(
                response.pixels,
                response.width,
                response.height,
                response.width * 4,
                QImage.Format.Format_RGBA8888_Premultiplied,
            ).copy()
            image.setDevicePixelRatio(self._render_ratio)
            self._trajectory_background = QPixmap.fromImage(image)
        self.update()

    def set_monitor(self, monitor: MonitorGeometry) -> None:
        self._monitor = monitor
        self._rebuild_groups()
        self.invalidate_cache()

    def set_scenario(self, scenario: Scenario) -> None:
        self._scenario = scenario
        self._rebuild_groups()
        self._completed_index = -1
        self.invalidate_cache()

    def _rebuild_groups(self) -> None:
        self._groups = []

        if self._scenario is None:
            return

        if self._monitor is None:
            self._groups = group_actions(self._scenario)
            return

        monitor = self._monitor
        batch: list[ScenarioAction] = []

        for action in self._scenario.actions:
            belongs = (
                monitor.primary if action.position is None else monitor.contains(action.position)
            )

            if belongs:
                batch.append(action)
                continue

            if batch:
                self._append_groups(batch)
                batch = []

        if batch:
            self._append_groups(batch)

    def _append_groups(self, actions: list[ScenarioAction]) -> None:
        groups = group_actions(Scenario(duration=0, actions=actions))

        for group in groups:
            group.number = len(self._groups) + 1
            self._groups.append(group)

    def invalidate_cache(self) -> None:
        self._render_timer.stop()
        self._render_generation = None

        if (
            self._dispatcher is not None
            and self._render_channel is not None
        ):
            self._dispatcher.invalidate(self._render_channel)

        self._trajectory_background = None
        self._background = None
        self._cache_key = None
        self._rows.clear()
        self._row_states.clear()
        self._row_regions.clear()
        self._progress_index = None
        self.update()

    def set_progress(self, event_index: int) -> None:
        if event_index == self._completed_index:
            return

        previous = self._completed_index
        self._completed_index = event_index

        if self._background is None or self._progress_index is None:
            self.update()
            return

        changed = self._progress_index.changed_rows(previous, event_index)

        for row in changed:
            action, _, _ = self._rows[row]
            self._row_states[row] = action.completed_count(event_index)

        if changed and self._render_generation is None:
            region = QRegion()

            for row in changed:
                region = region.united(QRegion(self._row_regions[row]))

            self.update(region)

    def reset_progress(self) -> None:
        self.set_progress(-1)

    def local_point(self, point: tuple[int, int]) -> QPointF:
        if self._monitor is not None:
            return QPointF(*self._monitor.to_local(point))

        return QPointF(
            point[0] - self.x(),
            point[1] - self.y(),
        )

    def _ensure_cache(self) -> None:
        ratio = self.devicePixelRatioF()

        key = (
            self.x(),
            self.y(),
            self.width(),
            self.height(),
            ratio,
            float(self.logicalDpiY()),
        )

        if (
            self._background is not None
            and self._cache_key == key
        ):
            return

        self._rows.clear()
        self._row_states.clear()
        self._row_regions.clear()
        self._progress_index = None

        background = QPixmap(
            max(1, round(self.width() * ratio)),
            max(1, round(self.height() * ratio)),
        )
        background.setDevicePixelRatio(ratio)
        background.fill(Qt.GlobalColor.transparent)

        self._trajectory_background = None
        points: tuple[tuple[float, float], ...] | None = None

        if self._dispatcher is not None:
            try:
                points = self._submit_trajectory(ratio)
            except Exception:
                logger.exception("Failed to submit trajectory")
                self._render_timer.stop()
                self._render_generation = None
        if self._render_generation is None:
            self._trajectory_background = self._render_local_trajectory(ratio)

        painter = QPainter(background)

        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(self._font)

            self._draw_markers(painter)
            self._draw_groups(painter, points)
        finally:
            painter.end()

        self._row_states = [
            action.completed_count(self._completed_index)
            for action, _, _ in self._rows
        ]

        self._progress_index = ProgressIndex([
            action for action, _, _ in self._rows
        ])

        self._background = background
        self._cache_key = key

    def _render_local_trajectory(self, ratio: float) -> QPixmap:
        trajectory = QPixmap(
            max(1, round(self.width() * ratio)),
            max(1, round(self.height() * ratio)),
        )
        trajectory.setDevicePixelRatio(ratio)
        trajectory.fill(Qt.GlobalColor.transparent)
        with QPainter(trajectory) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(self._font)
            self._draw_trajectory(painter)
        return trajectory

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._scenario is None:
            return

        self._ensure_cache()

        painter = QPainter(self)

        try:
            if self._render_generation is not None:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                painter.fillRect(event.rect(), Qt.GlobalColor.transparent)
                return

            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(self._font)

            if self._trajectory_background is not None:
                painter.drawPixmap(0, 0, self._trajectory_background)

            if self._background is not None:
                painter.drawPixmap(0, 0, self._background)

            self._paint_region = event.region()
            try:
                self._draw_progress(painter)
            finally:
                self._paint_region = None
        finally:
            painter.end()

    def _draw_trajectory(self, painter: QPainter) -> None:
        scenario = self._scenario

        if scenario is None:
            return

        pen = QPen(QColor("#60a5fa"), 2)
        pen.setStyle(Qt.PenStyle.DashLine)

        painter.setBrush(Qt.BrushStyle.NoBrush)

        if scenario.trajectory:
            batch_size = 128
            dash_period = sum(pen.dashPattern())
            dash_offset = 0.0

            previous = self.local_point(scenario.trajectory[0])
            path = QPainterPath()
            path.moveTo(previous)

            length = 0.0
            segments = 0

            for path_point in scenario.trajectory[1:]:
                current = self.local_point(path_point)

                path.lineTo(current)

                length += hypot(
                    current.x() - previous.x(),
                    current.y() - previous.y(),
                )

                previous = current
                segments += 1

                if segments == batch_size:
                    pen.setDashOffset(dash_offset)
                    painter.setPen(pen)
                    painter.drawPath(path)

                    dash_offset = (
                        dash_offset + length / pen.widthF()
                    ) % dash_period

                    path = QPainterPath()
                    path.moveTo(previous)
                    length = 0.0
                    segments = 0

            if segments:
                pen.setDashOffset(dash_offset)
                painter.setPen(pen)
                painter.drawPath(path)

    def _draw_markers(self, painter: QPainter) -> None:
        scenario = self._scenario
        if scenario is None:
            return

        for point, color, label in (
            (scenario.start, "#22c55e", "Старт"),
            (scenario.end, "#ef4444", "Конец"),
        ):
            if point is None:
                continue

            if self._monitor is not None and not self._monitor.contains(point):
                continue

            position = self.local_point(point)

            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.setBrush(QColor(color))
            painter.drawEllipse(position, 6, 6)

            painter.setPen(QColor(color))
            painter.drawText(
                position + QPointF(10, -10),
                label,
            )

    def _iter_local_trajectory(
        self,
    ) -> Iterator[tuple[float, float]]:
        scenario = self._scenario

        if scenario is None:
            return

        monitor = self._monitor

        if monitor is not None:
            yield from map(monitor.to_local, scenario.trajectory)
            return

        origin_x = self.x()
        origin_y = self.y()

        for x, y in scenario.trajectory:
            yield float(x - origin_x), float(y - origin_y)

    def _prepare_local_trajectory(
        self, points: tuple[tuple[float, float], ...] | None = None
    ) -> list[tuple[int, int]]:
        return [
            (round(x), round(y))
            for x, y in (self._iter_local_trajectory() if points is None else points)
        ]

    def _build_trajectory_index(
        self, trajectory: list[tuple[int, int]]
    ) -> TrajectoryIndex:
        return TrajectoryIndex(trajectory)

    def _prepare_group_labels(
        self, group: ActionGroup, metrics: QFontMetrics
    ) -> tuple[list[ActionRun], int, int]:
        runs = compress_actions(group.actions)
        labels = [
            run.display_label()
            if run.count == 1
            else f"{run.number:02d}  {run.label} ×{run.count}/{run.count}"
            for run in runs
        ]

        width = max(
            160,
            max(metrics.horizontalAdvance(text) for text in labels) + 48,
        )
        height = 34 + len(runs) * 24

        return runs, width, height

    def _place_group_label(
        self,
        anchor: tuple[int, int],
        width: int,
        height: int,
        bounds: Rect,
        occupied: OccupiedIndex,
        trajectory_index: TrajectoryIndex,
    ) -> Rect | None:
        return place_label_avoiding_trajectory(
            anchor, width, height, bounds, occupied, trajectory_index
        )

    def _paint_group(
        self,
        painter: QPainter,
        group: ActionGroup,
        anchor: tuple[int, int],
        rect: Rect,
        runs: list[ActionRun],
    ) -> None:
        painter.setPen(QPen(QColor("#94a3b8"), 1))
        painter.drawLine(
            QPointF(*anchor),
            QPointF(
                rect.x + rect.width / 2,
                rect.y + rect.height / 2,
            ),
        )

        painter.setBrush(QColor("#60a5fa"))
        painter.drawEllipse(QPointF(*anchor), 4, 4)

        painter.setPen(QPen(QColor("#475569"), 1))
        painter.setBrush(QColor(23, 27, 34, 235))
        painter.drawRoundedRect(
            QRectF(rect.x, rect.y, rect.width, rect.height),
            8,
            8,
        )

        painter.setPen(QColor("#94a3b8"))
        painter.drawText(
            QPointF(rect.x + 12, rect.y + 20),
            f"Группа {group.number:02d}",
        )

        for index, action in enumerate(runs):
            y = rect.y + 30 + index * 24
            self._rows.append((action, rect.x, y))
            self._row_regions.append(
                QRect(rect.x, y - 8, rect.width, 32)
            )

    def _draw_groups(
        self, painter: QPainter, points: tuple[tuple[float, float], ...] | None = None
    ) -> None:
        bounds = Rect(0, 0, self.width(), self.height())
        occupied = OccupiedIndex()

        trajectory = self._prepare_local_trajectory(points)
        trajectory_index = self._build_trajectory_index(trajectory)

        metrics = painter.fontMetrics()
        hidden = 0

        for group in self._groups:
            if self._monitor is not None:
                if group.position is None:
                    if not self._monitor.primary:
                        continue
                elif not self._monitor.contains(group.position):
                    continue

            if group.position is None:
                anchor = (20, 20)
            else:
                point = self.local_point(group.position)
                anchor = (int(point.x()), int(point.y()))

                if not (0 <= anchor[0] < self.width() and 0 <= anchor[1] < self.height()):
                    continue

            runs, width, height = self._prepare_group_labels(group, metrics)

            rect = self._place_group_label(
                anchor, width, height, bounds, occupied, trajectory_index
            )

            if rect is None:
                hidden += len(group.actions)
                continue

            occupied.append(rect)

            self._paint_group(painter, group, anchor, rect, runs)

        if hidden:
            painter.setPen(QColor("#fbbf24"))
            painter.drawText(
                QPointF(16, self.height() - 16),
                f"Не поместилось действий: {hidden}",
            )

    def _draw_progress(self, painter: QPainter) -> None:
        region = self._paint_region

        for row, (action, x, y) in enumerate(self._rows):
            if region is not None and not region.intersects(self._row_regions[row]):
                continue

            count = self._row_states[row]
            completed = count == action.count
            color = "#22c55e" if completed else "#94a3b8"

            painter.setPen(QPen(QColor(color), 1))
            painter.setBrush(QColor(color) if completed else QColor(0, 0, 0, 0))

            painter.drawRoundedRect(
                QRectF(x + 12, y, 14, 14),
                3,
                3,
            )

            if completed:
                painter.setPen(QPen(QColor("#ffffff"), 2))

                painter.drawLine(
                    QPointF(x + 15, y + 7),
                    QPointF(x + 18, y + 10),
                )
                painter.drawLine(
                    QPointF(x + 18, y + 10),
                    QPointF(x + 23, y + 4),
                )

            painter.setPen(QColor("#86efac" if completed else "#e2e8f0"))

            painter.drawText(
                QPointF(x + 36, y + 12),
                action.display_label_for_count(count),
            )
