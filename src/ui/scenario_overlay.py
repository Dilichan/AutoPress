from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from src.core.monitor_geometry import MonitorGeometry
from src.core.scenario import Scenario, ScenarioAction
from src.core.scenario_geometry import Rect, TrajectoryIndex, place_label_avoiding_trajectory
from src.core.scenario_layout import ActionGroup, group_actions
from src.core.scenario_runs import ActionRun, compress_actions


class ScenarioOverlay(QWidget):
    def __init__(self) -> None:
        super().__init__()

        self._scenario: Scenario | None = None
        self._monitor: MonitorGeometry | None = None
        self._groups: list[ActionGroup] = []
        self._completed_index = -1
        self._background: QPixmap | None = None
        self._cache_key: tuple[int, int, int, int, float, float] | None = None
        self._rows: list[tuple[ActionRun, int, int]] = []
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
        self._background = None
        self._cache_key = None
        self._rows.clear()
        self.update()

    def set_progress(self, event_index: int) -> None:
        if event_index != self._completed_index:
            self._completed_index = event_index
            self.update()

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

        if self._background is not None and self._cache_key == key:
            return

        self._rows.clear()

        background = QPixmap(
            max(1, round(self.width() * ratio)),
            max(1, round(self.height() * ratio)),
        )
        background.setDevicePixelRatio(ratio)
        background.fill(Qt.GlobalColor.transparent)

        painter = QPainter(background)

        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(self._font)

            self._draw_trajectory(painter)
            self._draw_groups(painter)
        finally:
            painter.end()

        self._background = background
        self._cache_key = key

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._scenario is None:
            return

        self._ensure_cache()

        painter = QPainter(self)

        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(self._font)

            if self._background is not None:
                painter.drawPixmap(0, 0, self._background)

            self._draw_progress(painter)
        finally:
            painter.end()

    def _draw_trajectory(self, painter: QPainter) -> None:
        scenario = self._scenario

        if scenario is None:
            return

        path = QPainterPath()

        if scenario.trajectory:
            path.moveTo(self.local_point(scenario.trajectory[0]))

            for path_point in scenario.trajectory[1:]:
                path.lineTo(self.local_point(path_point))

        pen = QPen(QColor("#60a5fa"), 2)
        pen.setStyle(Qt.PenStyle.DashLine)

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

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

    def _draw_groups(self, painter: QPainter) -> None:
        bounds = Rect(0, 0, self.width(), self.height())
        occupied: list[Rect] = []

        trajectory = (
            [
                (round(local.x()), round(local.y()))
                for local in map(self.local_point, self._scenario.trajectory)
            ]
            if self._scenario is not None
            else []
        )

        trajectory_index = TrajectoryIndex(trajectory)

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

            rect = place_label_avoiding_trajectory(
                anchor, width, height, bounds, occupied, trajectory_index
            )

            if rect is None:
                hidden += len(group.actions)
                continue

            occupied.append(rect)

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

        if hidden:
            painter.setPen(QColor("#fbbf24"))
            painter.drawText(
                QPointF(16, self.height() - 16),
                f"Не поместилось действий: {hidden}",
            )

    def _draw_progress(self, painter: QPainter) -> None:
        for action, x, y in self._rows:
            completed = action.is_completed(self._completed_index)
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
                action.display_label(self._completed_index),
            )
