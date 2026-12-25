from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen

from src.ui.scenario_overlay import ScenarioOverlay


def draw_reference_progress(self: ScenarioOverlay, painter: QPainter) -> None:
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
