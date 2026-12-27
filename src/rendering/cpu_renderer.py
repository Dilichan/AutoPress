from math import hypot
from threading import Event

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)

from src.rendering.protocol import RenderRequest, RenderResponse

# Smaller paths reduce the cost of Qt's dashed stroker on overlapping segments.
BATCH_SIZE = 8
CANCELLATION_CHECK_INTERVAL = 128


class RenderCancelled(RuntimeError):
    pass


class CpuRenderer:
    def cancel(self) -> None:
        self._cancelled.set()

    def __init__(self) -> None:
        self._cancelled = Event()

    def _check_cancelled(self) -> None:
        if self._cancelled.is_set():
            raise RenderCancelled("CPU rendering cancelled")

    def render(self, request: RenderRequest) -> RenderResponse:
        self._check_cancelled()
        width = request.physical_width
        height = request.physical_height

        image = QImage(
            width,
            height,
            QImage.Format.Format_RGBA8888_Premultiplied,
        )

        if image.isNull():
            raise RuntimeError("CPU framebuffer allocation failed")

        image.setDevicePixelRatio(request.pixel_ratio)
        image.fill(Qt.GlobalColor.transparent)
        self._check_cancelled()

        if len(request.points) >= 2:
            painter = QPainter(image)

            if not painter.isActive():
                raise RuntimeError("CPU painter activation failed")

            try:
                painter.setRenderHint(
                    QPainter.RenderHint.Antialiasing
                )
                self._draw(painter, request)
            finally:
                painter.end()

        self._check_cancelled()

        if image.bytesPerLine() != width * 4:
            raise RuntimeError("Unexpected image stride")

        pixels = bytes(image.constBits())
        self._check_cancelled()

        return RenderResponse(
            request_id=request.request_id,
            width=width,
            height=height,
            pixels=pixels,
        )

    def _draw(
        self,
        painter: QPainter,
        request: RenderRequest,
    ) -> None:
        pen = QPen(QColor("#60a5fa"), 2)
        pen.setStyle(Qt.PenStyle.DashLine)

        painter.setBrush(Qt.BrushStyle.NoBrush)

        dash_period = sum(pen.dashPattern())
        dash_offset = 0.0

        previous = request.points[0]
        path = QPainterPath()
        path.moveTo(*previous)

        length = 0.0
        segments = 0

        for index, current in enumerate(request.points):
            if index % CANCELLATION_CHECK_INTERVAL == 0:
                self._check_cancelled()

            if current == previous:
                continue

            path.lineTo(*current)

            length += hypot(
                current[0] - previous[0],
                current[1] - previous[1],
            )

            previous = current
            segments += 1

            if segments == BATCH_SIZE:
                self._check_cancelled()
                pen.setDashOffset(dash_offset)
                painter.setPen(pen)
                painter.drawPath(path)

                dash_offset = (
                    dash_offset + length / pen.widthF()
                ) % dash_period

                path = QPainterPath()
                path.moveTo(*previous)

                length = 0.0
                segments = 0

        self._check_cancelled()

        if segments:
            pen.setDashOffset(dash_offset)
            painter.setPen(pen)
            painter.drawPath(path)
