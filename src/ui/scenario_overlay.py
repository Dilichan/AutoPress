from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from src.core.scenario import Scenario
from src.core.scenario_geometry import Rect, place_label_avoiding_trajectory
from src.core.scenario_layout import ActionGroup, group_actions


class ScenarioOverlay(QWidget):
    def __init__(self) -> None:
        super().__init__()

        self._scenario: Scenario | None = None
        self._groups: list[ActionGroup] = []
        self._completed_index = -1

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

    def set_scenario(self, scenario: Scenario) -> None:
        self._scenario = scenario
        self._groups = group_actions(scenario)
        self._completed_index = -1
        self.update()

    def set_progress(self, event_index: int) -> None:
        if event_index != self._completed_index:
            self._completed_index = event_index
            self.update()

    def reset_progress(self) -> None:
        self.set_progress(-1)

    def local_point(self, point: tuple[int, int]) -> QPointF:
        return QPointF(
            point[0] - self.x(),
            point[1] - self.y(),
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._scenario is None:
            return

        painter = QPainter(self)

        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(QFont("Segoe UI", 10))

            self._draw_trajectory(painter)
            self._draw_groups(painter)
        finally:
            painter.end()

    def _draw_trajectory(self, painter: QPainter) -> None:
        scenario = self._scenario

        if scenario is None:
            return

        pen = QPen(QColor("#60a5fa"), 2)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)

        for first, second in zip(
            scenario.trajectory,
            scenario.trajectory[1:],
            strict=False,
        ):
            painter.drawLine(
                self.local_point(first),
                self.local_point(second),
            )

        for point, color, label in (
            (scenario.start, "#22c55e", "Старт"),
            (scenario.end, "#ef4444", "Конец"),
        ):
            if point is None:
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
            [(x - self.x(), y - self.y()) for x, y in self._scenario.trajectory]
            if self._scenario is not None
            else []
        )
        metrics = painter.fontMetrics()
        hidden = 0

        for group in self._groups:
            if group.position is None:
                anchor = (20, 20)
            else:
                point = self.local_point(group.position)
                anchor = (int(point.x()), int(point.y()))

                if not (0 <= anchor[0] < self.width() and 0 <= anchor[1] < self.height()):
                    continue

            labels = [f"{action.number:02d}  {action.label}" for action in group.actions]

            width = max(
                160,
                max(metrics.horizontalAdvance(text) for text in labels) + 48,
            )
            height = 34 + len(labels) * 24

            rect = place_label_avoiding_trajectory(
                anchor, width, height, bounds, occupied, trajectory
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

            for index, action in enumerate(group.actions):
                y = rect.y + 30 + index * 24
                completed = action.event_index <= self._completed_index

                color = "#22c55e" if completed else "#94a3b8"

                painter.setPen(QPen(QColor(color), 1))
                painter.setBrush(QColor(color) if completed else QColor(0, 0, 0, 0))

                painter.drawRoundedRect(
                    QRectF(rect.x + 12, y, 14, 14),
                    3,
                    3,
                )

                if completed:
                    painter.setPen(QPen(QColor("#ffffff"), 2))
                    painter.drawLine(
                        QPointF(rect.x + 15, y + 7),
                        QPointF(rect.x + 18, y + 10),
                    )
                    painter.drawLine(
                        QPointF(rect.x + 18, y + 10),
                        QPointF(rect.x + 23, y + 4),
                    )

                painter.setPen(QColor("#86efac" if completed else "#e2e8f0"))

                painter.drawText(
                    QPointF(rect.x + 36, y + 12),
                    labels[index],
                )

        if hidden:
            painter.setPen(QColor("#fbbf24"))
            painter.drawText(
                QPointF(16, self.height() - 16),
                f"Не поместилось действий: {hidden}",
            )
