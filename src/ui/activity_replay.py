from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from time import monotonic

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen, QRegion, QScreen
from PySide6.QtWidgets import QApplication, QWidget

from src.backends.monitors import enumerate_monitors
from src.core.activity_replay import ActivityClip, DesktopPoint, ReplayFrame
from src.core.monitor_geometry import MonitorGeometry
from src.ui.activity_service import ActivityService
from src.ui.monitor_adapter import match_monitor

TRACE = QColor("#93c5fd")
CLICK = QColor("#4ade80")
SCROLL = QColor("#fbbf24")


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
        self._fraction = self._progress = 0.0
        self._dirty = QRegion()

    def point(self, position: DesktopPoint | None) -> QPointF | None:
        if position is None:
            return None
        point = position.on_screen(self.monitor)
        return QPointF(*point) if point is not None else None

    def badge_rect(self) -> QRect:
        width = min(350, max(1, self.width() - 24))
        return QRect((self.width() - width) // 2, max(6, self.height() - 112), width, 61)

    def set_frame(
        self, frames: tuple[ReplayFrame, ...], fraction: float, progress: float,
    ) -> None:
        self._frames, self._fraction, self._progress = frames, fraction, progress
        region = QRegion()
        if self.monitor.primary:
            region |= QRegion(self.badge_rect().adjusted(-3, -3, 3, 3))
        points = [
            point for frame in frames for position in (frame.start, frame.cursor)
            if (point := self.point(position)) is not None
        ]
        for frame in frames:
            for position in (frame.click, frame.scroll):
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
                    contiguous = frame.recorded_ms - previous_time <= 2500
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
                age = (count - index - 1 + self._fraction) / count
                self.effect(painter, self.point(frame.click), CLICK, age)
                self.effect(painter, self.point(frame.scroll), SCROLL, age, frame.scroll_amount)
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
    ) -> None:
        if point is None or age >= 1:
            return
        color = QColor(ink)
        color.setAlpha(round(220 * (1 - age)))
        painter.setPen(QPen(color, 2))
        radius = 8 + 16 * age
        painter.drawEllipse(point, radius, radius)
        if amount:
            sign = -1 if amount > 0 else 1
            tip = point + QPointF(0, sign * radius)
            painter.drawLine(point, tip)
            painter.drawLine(tip, tip + QPointF(-5, -sign * 6))
            painter.drawLine(tip, tip + QPointF(5, -sign * 6))

    def paint_badge(self, painter: QPainter) -> None:
        box = self.badge_rect()
        painter.setPen(QPen(QColor("#43516a"), 1))
        painter.setBrush(QColor(17, 24, 38, 230))
        painter.drawRoundedRect(box, 11, 11)
        latest = self._frames[-1] if self._frames else None
        time = datetime.fromtimestamp(latest.recorded_ms / 1000).strftime("%H:%M") if latest else ""
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setPen(QColor("#e5edff"))
        caption = f"История за 24 часа   ·   {time}" if time else "История за 24 часа"
        painter.drawText(box.adjusted(12, 4, -12, -34), align, caption)
        painter.setPen(QColor("#afbdd5"))
        painter.drawText(
            box.adjusted(12, 26, -12, -13), align, "Ctrl+Alt+A — остановить",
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
            self._load = self.service.recent_replay()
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
                self.notify("История активности", "За последние 24 часа нет записанных действий.")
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
        progress = min(1.0, elapsed / (clip.seconds - 0.4))
        position = min(progress * len(clip.frames), len(clip.frames) - 0.001)
        index = int(position)
        tail = max(1, min(24, round(0.65 * len(clip.frames) / clip.seconds)))
        frames = clip.frames[max(0, index - tail + 1):index + 1]
        for window in self._windows:
            window.set_frame(frames, position - index, progress)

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
