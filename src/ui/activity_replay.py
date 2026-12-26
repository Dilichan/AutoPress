from bisect import bisect_left, bisect_right
from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from itertools import groupby
from time import monotonic

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen, QRegion, QScreen
from PySide6.QtWidgets import QApplication, QWidget

from src.backends.monitors import enumerate_monitors
from src.core.activity_replay import (
    ACTION_DISPLAY_SECONDS,
    REPLAY_SPEED,
    ActivityClip,
    DesktopPoint,
    ReplayFrame,
)
from src.core.monitor_geometry import MonitorGeometry
from src.ui.activity_service import ActivityService
from src.ui.monitor_adapter import match_monitor

TRACE = QColor("#93c5fd")
CLICK = QColor("#4ade80")
SCROLL = QColor("#fbbf24")
CLICK_NAMES = {"left": "ЛКМ", "right": "ПКМ", "middle": "СКМ", "x1": "X1", "x2": "X2"}


def action_caption(frame: ReplayFrame) -> str:
    parts = []
    for label, clicks in groupby(frame.clicks, key=lambda click: click[1]):
        name = CLICK_NAMES.get(label, "Клик")
        count = sum(1 for _ in clicks)
        parts.append(f"{name} ×{count}" if count > 1 else name)
    if frame.scroll is not None:
        direction = ""
        if frame.scroll_axis == "vertical":
            direction = " ↑" if frame.scroll_amount > 0 else " ↓"
        elif frame.scroll_axis == "horizontal":
            direction = " →" if frame.scroll_amount > 0 else " ←"
        parts.append(f"Прокрутка{direction}")
    if frame.keys:
        parts.append(f"Клавиатура ×{frame.keys}")
    return "  ·  ".join(parts) or "Движение мыши"


class ActivityOverlay(QWidget):
    def __init__(self, monitor: MonitorGeometry) -> None:
        super().__init__()
        self.monitor = monitor
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._frames: tuple[ReplayFrame, ...] = ()
        self._ages: tuple[float, ...] = ()
        self._fraction = self._progress = 0.0
        self._dirty = QRegion()

    def point(self, position: DesktopPoint | None) -> QPointF | None:
        if position is None:
            return None
        point = position.on_screen(self.monitor)
        return QPointF(*point) if point is not None else None

    def badge_rect(self) -> QRect:
        width = min(490, max(1, self.width() - 24))
        return QRect((self.width() - width) // 2, max(6, self.height() - 162), width, 124)

    def set_frame(
        self, frames: tuple[ReplayFrame, ...], fraction: float, progress: float,
        ages: tuple[float, ...],
    ) -> None:
        self._frames, self._fraction, self._progress = frames, fraction, progress
        self._ages = ages
        region = QRegion()
        if self.monitor.primary:
            region |= QRegion(self.badge_rect().adjusted(-3, -3, 3, 3))
        points = [
            point for frame in frames for position in (frame.start, frame.cursor)
            if (point := self.point(position)) is not None
        ]
        for frame in frames:
            for position in (*(position for position, _ in frame.clicks), frame.scroll):
                point = self.point(position)
                if point is not None:
                    effect = QRectF(point.x() - 35, point.y() - 35, 70, 70).toAlignedRect()
                    region |= QRegion(effect)
        for first, second in zip(points, points[1:], strict=False):
            line = QRectF(first, second).normalized().adjusted(-13, -13, 13, 13)
            region |= QRegion(line.toAlignedRect())
        if points:
            point = points[-1]
            region |= QRegion(QRectF(point.x() - 13, point.y() - 13, 26, 26).toAlignedRect())
        self.update(region | self._dirty)
        self._dirty = region

    def paintEvent(self, event: QPaintEvent) -> None:
        with QPainter(self) as painter:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(event.rect(), Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            previous: QPointF | None = None
            previous_time = 0
            count = len(self._frames)
            for index, frame in enumerate(self._frames):
                start, cursor = self.point(frame.start), self.point(frame.cursor)
                newest = index == count - 1
                if newest and start is not None and cursor is not None:
                    cursor = start + (cursor - start) * self._fraction
                fade = (index + 1) / count
                if cursor is not None:
                    contiguous = frame.recorded_ms - previous_time <= 1500
                    line_start = previous if previous is not None and contiguous else start
                    if line_start is not None:
                        self.stroke(painter, line_start, cursor, fade)
                    previous = cursor
                    previous_time = frame.recorded_ms
                    if newest:
                        painter.setPen(QPen(QColor("#eff6ff"), 2))
                        painter.setBrush(TRACE)
                        painter.drawEllipse(cursor, 4, 4)
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                elif frame.cursor is not None:
                    previous = None
                age = self._ages[index]
                for position, _ in frame.clicks:
                    self.effect(painter, self.point(position), CLICK, age)
                self.effect(
                    painter, self.point(frame.scroll), SCROLL, age,
                    frame.scroll_amount, frame.scroll_axis,
                )
            if self.monitor.primary:
                self.paint_badge(painter)

    @staticmethod
    def stroke(painter: QPainter, first: QPointF, second: QPointF, fade: float) -> None:
        color = QColor(TRACE)
        color.setAlpha(round(54 * fade))
        pen = QPen(color, 9)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(first, second)
        color.setAlpha(round(225 * fade))
        pen.setColor(color)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.drawLine(first, second)

    @staticmethod
    def effect(
        painter: QPainter, point: QPointF | None, ink: QColor, age: float, amount: int = 0,
        axis: str = "",
    ) -> None:
        if point is None or age >= 1:
            return
        color = QColor(ink)
        color.setAlpha(round(220 * (1 - age)))
        painter.setPen(QPen(color, 2))
        radius = 8 + 16 * age
        painter.drawEllipse(point, radius, radius)
        if amount and axis in ("horizontal", "vertical"):
            sign = 1 if amount > 0 else -1
            direction = QPointF(sign, 0) if axis == "horizontal" else QPointF(0, -sign)
            cross = QPointF(direction.y(), direction.x()) * 5
            tip = point + direction * radius
            painter.drawLine(point, tip)
            painter.drawLine(tip, tip - direction * 6 + cross)
            painter.drawLine(tip, tip - direction * 6 - cross)

    def paint_badge(self, painter: QPainter) -> None:
        box = self.badge_rect()
        painter.setPen(QPen(QColor("#43516a"), 1))
        painter.setBrush(QColor(17, 24, 38, 230))
        painter.drawRoundedRect(box, 11, 11)
        latest = self._frames[-1] if self._frames else None
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        content_width = max(0, box.width() - 24)
        if latest is not None:
            recorded = datetime.fromtimestamp(latest.recorded_ms / 1000).strftime("%d.%m %H:%M:%S")
            caption = f"{recorded}  ·  {latest.application}" if latest.application else recorded
            elide = Qt.TextElideMode.ElideRight
            painter.setPen(QColor("#afbdd5"))
            painter.drawText(
                QRect(box.x() + 12, box.y() + 6, content_width, 20), align,
                painter.fontMetrics().elidedText(caption, elide, content_width),
            )
            painter.save()
            font = painter.font()
            font.setPointSizeF(max(11.0, font.pointSizeF()))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#e5edff"))
            actions = [
                frame for frame in self._frames
                if frame.clicks or frame.scroll is not None or frame.keys
            ][-3:]
            for index, frame in enumerate(actions or [latest]):
                recorded = datetime.fromtimestamp(frame.recorded_ms / 1000).strftime("%H:%M:%S")
                description = f"{recorded}  ·  {action_caption(frame)}"
                painter.drawText(
                    QRect(box.x() + 12, box.y() + 28 + index * 21, content_width, 22), align,
                    painter.fontMetrics().elidedText(description, elide, content_width),
                )
            painter.restore()
        painter.setPen(QColor("#afbdd5"))
        painter.drawText(
            QRect(box.x() + 12, box.y() + 91, content_width, 20), align,
            "Ctrl+Alt+A — остановить",
        )
        bar = QRectF(box.x() + 12, box.bottom() - 8, max(0, box.width() - 24), 3)
        painter.fillRect(bar, QColor("#344259"))
        bar.setWidth(bar.width() * self._progress)
        painter.fillRect(bar, TRACE)


class ActivityReplay(QObject):
    def __init__(self, service: ActivityService, notify: Callable[[str, str], None]) -> None:
        super().__init__()
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            raise RuntimeError("QApplication is required")
        self.app = app
        self.service = service
        self.notify = notify
        self._load: Future[ActivityClip] | None = None
        self._clip: ActivityClip | None = None
        self._windows: list[ActivityOverlay] = []
        self._started = 0.0
        self._timer = QTimer(self, interval=33)
        self._timer.timeout.connect(self.tick)
        self.app.screenAdded.connect(self.screen_added)
        self.app.screenRemoved.connect(self.screen_removed)
        for screen in self.app.screens():
            screen.geometryChanged.connect(self.refresh_screens)

    @property
    def active(self) -> bool:
        return self._load is not None or self._clip is not None

    def toggle(self) -> None:
        if self.active:
            self.stop()
        else:
            self.start()

    def start(self, start_ms: int | None = None) -> None:
        self.stop()
        self._load = self.service.recent_replay(start_ms)
        self._timer.start()

    def tick(self) -> None:
        if self._load is not None:
            if not self._load.done():
                return
            try:
                loaded = self._load.result()
            except Exception:
                self.stop()
                self.notify(
                    "История активности", "Не удалось прочитать историю за последние 24 часа.",
                )
                return
            self._load = None
            if not loaded.frames:
                self.stop()
                self.notify("История активности", "На выбранном отрезке нет записанных действий.")
                return
            self._clip = loaded
            self._started = monotonic()
            self.refresh_screens()
        clip = self._clip
        if clip is None:
            return
        elapsed = monotonic() - self._started
        if elapsed >= clip.seconds:
            self.stop()
            return
        index = bisect_right(clip.starts, elapsed) - 1
        start = clip.starts[index]
        next_start = clip.starts[index + 1] if index + 1 < len(clip.starts) else clip.seconds
        motion_seconds = min(next_start - start, 1.0 / REPLAY_SPEED)
        fraction = min(1.0, (elapsed - start) / motion_seconds)
        first = bisect_left(clip.starts, elapsed - ACTION_DISPLAY_SECONDS)
        frames = clip.frames[first:index + 1]
        ages = tuple((elapsed - at) / ACTION_DISPLAY_SECONDS for at in clip.starts[first:index + 1])
        for window in self._windows:
            window.set_frame(frames, fraction, elapsed / clip.seconds, ages)

    def screen_added(self, screen: QScreen) -> None:
        screen.geometryChanged.connect(self.refresh_screens)
        self.refresh_screens()

    def screen_removed(self, screen: QScreen) -> None:
        screen.geometryChanged.disconnect(self.refresh_screens)
        QTimer.singleShot(0, self.refresh_screens)

    def refresh_screens(self) -> None:
        if self._clip is None:
            return
        self.clear_windows()
        try:
            monitors = enumerate_monitors()
        except OSError:
            return
        for screen in self.app.screens():
            try:
                monitor = match_monitor(screen, monitors)
            except RuntimeError:
                continue
            window = ActivityOverlay(monitor)
            window.winId()
            handle = window.windowHandle()
            if handle is not None:
                handle.setScreen(screen)
            window.setGeometry(screen.geometry())
            self._windows.append(window)
            window.show()

    def clear_windows(self) -> None:
        for window in self._windows:
            window.close()
            window.deleteLater()
        self._windows.clear()

    def stop(self) -> None:
        self._timer.stop()
        if self._load is not None:
            self._load.cancel()
            self._load = None
        self._clip = None
        self.clear_windows()

    def close(self) -> None:
        self.stop()
        self.app.screenAdded.disconnect(self.screen_added)
        self.app.screenRemoved.disconnect(self.screen_removed)
        for screen in self.app.screens():
            screen.geometryChanged.disconnect(self.refresh_screens)
