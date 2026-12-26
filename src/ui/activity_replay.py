import json
from bisect import bisect_left, bisect_right
from concurrent.futures import Future
from datetime import date
from time import monotonic
from typing import Any

from PySide6.QtCore import QDate, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from src.core.activity import ACTIVE, CLICK, FOCUS, KEYS, MOVE, SCROLL, ActivityRow
from src.core.key_timer import format_countdown
from src.ui.activity_service import ActivityService

DAY_MS = 86_400_000
WINDOW_MS = 60_000


class ActivityTimeline(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(8)
        self.minutes: list[int] = []

    def paintEvent(self, event: QPaintEvent) -> None:
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor("#303a49"))
            width = self.width() / 1440
            for minute in self.minutes:
                painter.fillRect(QRectF(minute * width, 0, max(1, width), 8), QColor("#79d89d"))


class ActivityCanvas(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(580, 320)
        self.monitors: list[list[int]] = []
        self.points: list[ActivityRow] = []
        self.heat: list[tuple[int, int, int]] = []
        self.position = 0

    def paintEvent(self, event: QPaintEvent) -> None:
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("#171b22"))
            if not self.monitors:
                painter.setPen(QColor("#93a4b8"))
                painter.drawText(
                    self.rect(), Qt.AlignmentFlag.AlignCenter, "Нет данных о мониторах"
                )
                return
            left = min(m[0] for m in self.monitors)
            top = min(m[1] for m in self.monitors)
            width = max(x + w for x, y, w, h in self.monitors) - left
            height = max(y + h for x, y, w, h in self.monitors) - top
            if width <= 0 or height <= 0:
                return
            scale = min((self.width() - 32) / width, (self.height() - 32) / height)
            dx, dy = (self.width() - width * scale) / 2, (self.height() - height * scale) / 2

            def point(x: int, y: int) -> QPointF:
                return QPointF(dx + (x - left) * scale, dy + (y - top) * scale)

            painter.setPen(QPen(QColor("#526176")))
            for x, y, w, h in self.monitors:
                frame = QRectF(point(x, y), point(x + w, y + h))
                painter.fillRect(frame, QColor("#222b39"))
                painter.drawRect(frame)
            if self.heat:
                maximum = max(row[2] for row in self.heat)
                for x, y, count in self.heat:
                    frame = QRectF(point(x * 128, y * 128), point((x + 1) * 128, (y + 1) * 128))
                    painter.fillRect(
                        frame, QColor(255, 131, 64, round(144 * (count / maximum) ** 0.5))
                    )
            previous = None
            for row in self.points:
                if row.kind not in (MOVE, CLICK, SCROLL):
                    continue
                age = self.position - row.moment
                alpha = max(0, 220 - age // 14)
                current = point(row.x, row.y)
                if row.kind == MOVE:
                    painter.setPen(QPen(QColor(116, 169, 247, alpha), 2))
                    if previous is not None:
                        painter.drawLine(previous, current)
                    previous = current
                else:
                    color = (
                        QColor(121, 216, 157, alpha)
                        if row.kind == CLICK
                        else QColor(
                            248,
                            181,
                            99,
                            alpha,
                        )
                    )
                    painter.setPen(QPen(color, 2))
                    radius = 4 + min(22, age / 90)
                    painter.drawEllipse(current, radius, radius)
                    if row.kind == SCROLL:
                        sign = 1 if row.amount > 0 else -1
                        painter.drawLine(current, current + QPointF(0, -sign * radius * 2))
            if previous is not None:
                painter.setPen(QPen(QColor("#e5edf9"), 2))
                painter.drawEllipse(previous, 4, 4)


class ActivityReplay(QDialog):
    def __init__(self, service: ActivityService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("AutoPress — История активности")
        self.setStyleSheet("QDialog { background: #171b22; } QLabel, QCheckBox { color: #e5e7eb; }")
        self.resize(760, 550)
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setMaximumDate(QDate.currentDate())
        self.play = QPushButton("Воспроизвести")
        self.play.clicked.connect(self.toggle_play)
        self.speed = QComboBox()
        for speed_label, multiplier in [
            ("1×", 1),
            ("10×", 10),
            ("60×", 60),
            ("240×", 240),
            ("Сжать до 3 минут", 480),
        ]:
            self.speed.addItem(speed_label, multiplier)
        self.speed.setCurrentIndex(4)
        self.skip = QCheckBox("Пропускать простои")
        self.skip.setChecked(True)
        self.heat = QCheckBox("Тепловая карта")
        for widget in (self.date, self.play, self.speed, self.skip, self.heat):
            controls.addWidget(widget)
        layout.addLayout(controls)
        self.canvas = ActivityCanvas()
        layout.addWidget(self.canvas, 1)
        self.timeline = QSlider(Qt.Orientation.Horizontal)
        self.timeline.setRange(0, DAY_MS // 1000 - 1)
        self.timeline.valueChanged.connect(self.seek)
        layout.addWidget(self.timeline)
        self.activity_track = ActivityTimeline()
        layout.addWidget(self.activity_track)
        self.caption, self.statistics, self.status = QLabel(), QLabel(), QLabel()
        for label in (self.caption, self.statistics, self.status):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.intensity = QProgressBar()
        self.intensity.setRange(0, 30)
        self.intensity.setTextVisible(False)
        self.intensity.setFixedHeight(5)
        self.intensity.setAccessibleName("Интенсивность активности")
        layout.addWidget(self.intensity)
        maintenance = QHBoxLayout()
        today, remove, clear = (
            QPushButton("Сегодня"),
            QPushButton("Удалить день"),
            QPushButton("Очистить всё"),
        )
        today.clicked.connect(lambda: self.date.setDate(QDate.currentDate()))
        remove.clicked.connect(lambda: self.remove(False))
        clear.clicked.connect(lambda: self.remove(True))
        for button in (today, remove, clear):
            maintenance.addWidget(button)
        layout.addLayout(maintenance)
        self.date.dateChanged.connect(self.load)
        self.heat.toggled.connect(lambda _: self.paint_frame())
        self._clock = QTimer(self, interval=33)
        self._clock.timeout.connect(self.tick)
        self._poll = QTimer(self, interval=150)
        self._poll.timeout.connect(self.poll)
        self._step = 0.0
        self._position = 0
        self._last = monotonic()
        self._summary: dict[str, Any] = {}
        self._summary_job: Future[dict[str, Any]] | None = None
        self._days_job: Future[tuple[list[str], int]] | None = None
        self._delete_job: Future[None] | None = None
        self._window_job: Future[list[ActivityRow]] | None = None
        self._rows: list[ActivityRow] = []
        self._moments: list[int] = []
        self._cached: tuple[str, int] | None = None
        self._requested: tuple[str, int] | None = None
        self._days: tuple[list[str], int] = ([], 0)
        self._last_update = 0.0
        self.load()
        self._poll.start()

    def selected_day(self) -> str:
        return self.date.date().toString(Qt.DateFormat.ISODate)

    def load(self) -> None:
        if self._summary_job is not None:
            self._summary_job.cancel()
        self._summary_job = self.service.store.summary(self.selected_day())
        if self._days_job is None:
            self._days_job = self.service.store.days()
        self._summary = {}
        self.activity_track.minutes = []
        self.activity_track.update()
        self._cached = None
        self._rows = []
        self._moments = []
        self.seek(0)

    def seek(self, value: int) -> None:
        self._position = value * 1000
        self._step = float(self._position)
        self.paint_frame()

    def toggle_play(self) -> None:
        if self._clock.isActive():
            self._clock.stop()
            self.play.setText("Воспроизвести")
        else:
            self._last = monotonic()
            self._clock.start()
            self.play.setText("Пауза")

    def tick(self) -> None:
        now = monotonic()
        self._step += min(now - self._last, 0.5) * int(self.speed.currentData()) * 1000
        self._last = now
        self._position = min(DAY_MS - 1, int(self._step))
        minute = self._position // 60_000
        minutes = self._summary.get("minutes", [])
        if self.skip.isChecked() and minutes and minute not in minutes:
            next_minute = next((v for v in minutes if v > minute), None)
            self._position = DAY_MS - 1 if next_minute is None else next_minute * 60_000
            self._step = float(self._position)
        if self._position == DAY_MS - 1:
            self.toggle_play()
        self.timeline.blockSignals(True)
        self.timeline.setValue(self._position // 1000)
        self.timeline.blockSignals(False)
        self.paint_frame()

    def paint_frame(self) -> None:
        day = self.selected_day()
        bucket = self._position // WINDOW_MS * WINDOW_MS
        if (day, bucket) != self._cached and self._window_job is None:
            self._requested = day, bucket
            self._window_job = self.service.store.window(
                day, max(0, bucket - 4000), bucket + WINDOW_MS
            )
        first = bisect_left(self._moments, self._position - 3000)
        last = bisect_right(self._moments, self._position)
        visible = self._rows[first:last]
        current_app = next(
            (row.label for row in reversed(visible) if row.kind in (ACTIVE, FOCUS)), "Простой"
        )
        rate = sum(row.amount for row in visible if row.kind in (CLICK, KEYS))
        self.intensity.setValue(min(30, rate))
        self.caption.setText(
            f"{format_countdown(self._position // 1000)}   {current_app}   Действий за 3 с: {rate}"
        )
        monitors = self._summary.get("monitors", [])
        geometry = next((item[1] for item in reversed(monitors) if item[0] <= self._position), "[]")
        self.canvas.monitors = json.loads(geometry)
        self.canvas.position = self._position
        self.canvas.points = visible
        self.canvas.heat = self._summary.get("heat", []) if self.heat.isChecked() else []
        self.canvas.update()

    def poll(self) -> None:
        try:
            if self._delete_job is not None and self._delete_job.done():
                result, self._delete_job = self._delete_job, None
                result.result()
                self.load()
            if self._window_job is not None and self._window_job.done():
                window, self._window_job = self._window_job, None
                self._rows = window.result()
                self._cached = self._requested
                if self._cached is None or self._cached[0] != self.selected_day():
                    self._rows = []
                self._moments = [row.moment for row in self._rows]
                self.paint_frame()
            if self._summary_job is not None and self._summary_job.done():
                summary, self._summary_job = self._summary_job, None
                self._summary = summary.result()
                self.activity_track.minutes = self._summary.get("minutes", [])
                self.activity_track.update()
                counts = self._summary.get("counts", {})
                applications = " · ".join(
                    f"{name} {format_countdown(seconds // 1000)}"
                    for name, seconds in self._summary.get("applications", [])[:6]
                )
                self.statistics.setText(
                    f"Кликов: {counts.get(CLICK, 0)}   Нажатий: {counts.get(KEYS, 0)}"
                    f"   Смен окна: {counts.get(FOCUS, 0)}\n{applications}"
                )
                self.paint_frame()
            if self._days_job is not None and self._days_job.done():
                days, self._days_job = self._days_job, None
                self._days = days.result()
            _, size = self._days
            self.status.setText(f"{self.service.status} · {size / 1048576:.1f} МиБ")
            now = monotonic()
            if self.selected_day() == date.today().isoformat() and now - self._last_update > 5:
                if self._summary_job is None:
                    self._summary_job = self.service.store.summary(self.selected_day())
                    self._cached = None
                if self._days_job is None:
                    self._days_job = self.service.store.days()
                self._last_update = now
        except Exception:
            self.status.setText("Не удалось прочитать или изменить историю активности")

    def remove(self, all_days: bool) -> None:
        if self._delete_job is not None:
            return
        label = "всю историю" if all_days else f"историю за {self.selected_day()}"
        if (
            QMessageBox.question(self, "История активности", f"Удалить {label}?")
            == QMessageBox.StandardButton.Yes
        ):
            self._delete_job = self.service.delete(None if all_days else self.selected_day())

    def done(self, result: int) -> None:
        self._clock.stop()
        self._poll.stop()
        super().done(result)
