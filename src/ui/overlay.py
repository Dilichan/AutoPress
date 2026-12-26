from collections.abc import Callable, Mapping, Sequence
from time import monotonic

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QKeyEvent, QScreen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from src.core.hardware_metrics import HardwareMetric, HardwareReading
from src.core.playback_mode import PlaybackMode
from src.core.state import AppState
from src.storage.settings import OverlaySettings
from src.ui.hardware_metrics import HeaderMetrics, header_metrics

BASE_WIDTH = 320
HORIZONTAL_PADDING = 14


class Overlay(QWidget):
    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()

        self.settings = settings
        self.key_handler: Callable[[QKeyEvent], bool] | None = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._state = AppState.IDLE
        self.settings_open = False
        self.playback_mode = PlaybackMode.EXACT
        self.playback_cycle = 0
        self._started = monotonic()

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )

        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.setWindowOpacity(settings.opacity)

        self.panel = QWidget(self)
        self.panel.setObjectName("panel")
        self.panel.setStyleSheet("""
            QWidget#panel {
                background-color: #171b22;
                border: 1px solid #343b46;
                border-radius: 10px;
            }
            QLabel {
                color: #e5e7eb;
                background: transparent;
                border: none;
                font-family: Segoe UI;
                font-size: 13px;
            }
        """)

        self.heading = QLabel()
        self.brand = QLabel("AutoPress")
        self.brand.setStyleSheet("font-weight: 600;")
        self.fps_label = QLabel()
        self.fps_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.fps_label.setFixedWidth(93)
        self.fps_label.setStyleSheet("color: #93b4ed; font-weight: 600;")
        self.fps_label.hide()
        self.hardware_label = QLabel()
        self.hardware_label.setTextFormat(Qt.TextFormat.RichText)
        self.hardware_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.hardware_label.setWordWrap(True)
        self.hardware_label.hide()
        self._header = QHBoxLayout()
        self._header.setSpacing(9)
        self._header.addWidget(self.brand, 1)
        self._header.addWidget(self.fps_label)
        self._header.addWidget(self.hardware_label)
        self._hardware = HeaderMetrics("", "")
        self.timer_label = QLabel()
        self.timer_label.hide()
        self.activity_label = QLabel()
        self.activity_label.setStyleSheet("color: #4ade80;")
        self.activity_label.hide()

        self.selected_label = QLabel()
        self.selected_label.setTextFormat(Qt.TextFormat.PlainText)
        self.selected_label.setWordWrap(True)
        self.selected_label.setStyleSheet("color: #93b4ed; font-weight: 500;")
        self.selected_label.hide()
        self.details = QLabel()
        self.details.setWordWrap(True)

        content = QVBoxLayout(self.panel)
        content.setContentsMargins(HORIZONTAL_PADDING, 10, HORIZONTAL_PADDING, 10)
        content.setSpacing(6)
        content.addLayout(self._header)
        content.addWidget(self.heading)
        content.addWidget(self.selected_label)
        content.addWidget(self.timer_label)
        content.addWidget(self.activity_label)
        content.addWidget(self.details)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.panel)

        self.setFixedWidth(BASE_WIDTH)

        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.screenAdded.connect(self.screen_added)
            app.screenRemoved.connect(self.restore_position)
        for screen in QApplication.screens():
            screen.availableGeometryChanged.connect(self.restore_position)

        self.refresh()
        self.restore_position()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.key_handler is not None and self.key_handler(event):
            event.accept()
            return

        super().keyPressEvent(event)

    def focusNextPrevChild(self, next: bool) -> bool:
        if self._state == AppState.CONFIGURING:
            return False

        return super().focusNextPrevChild(next)

    def target_screen(self) -> QScreen | None:
        return next(
            (item for item in QApplication.screens() if item.name() == self.settings.monitor),
            QApplication.primaryScreen(),
        )

    def screen_added(self, screen: QScreen) -> None:
        screen.availableGeometryChanged.connect(self.restore_position)
        self.restore_position()

    def restore_position(self) -> None:
        screen = self.target_screen()
        if screen is None:
            return

        area = screen.availableGeometry()
        self.fit_header(area.width())
        self.adjustSize()

        x = self.settings.x
        y = self.settings.y

        if x is None:
            x = area.right() - self.width() - 15

        if y is None:
            y = area.top() + 16

        x = max(
            area.left(),
            min(x, area.right() - self.width() + 1),
        )
        y = max(
            area.top(),
            min(y, area.bottom() - self.height() + 1),
        )

        self.move(x, y)

    def set_state(self, state: AppState) -> None:
        if state != self._state:
            self._state = state
            self._started = monotonic()

        self.refresh()

    def set_selected_macro(self, name: str | None) -> None:
        self.selected_label.setText(name or "")
        self.selected_label.setVisible(bool(name))
        self.adjustSize()

    def set_fps(self, value: str) -> None:
        if self.fps_label.text() != value:
            visibility_changed = bool(self.fps_label.text()) != bool(value)
            self.fps_label.setText(value)
            self.fps_label.setVisible(bool(value))
            if visibility_changed:
                self.restore_position()

    def set_hardware_metrics(
        self,
        selected: Sequence[HardwareMetric],
        readings: Mapping[HardwareMetric, tuple[HardwareReading, ...]],
    ) -> None:
        metrics = header_metrics(selected, readings)
        if metrics == self._hardware:
            return
        change_width = metrics.width_sample != self._hardware.width_sample
        self._hardware = metrics
        self.hardware_label.setText(metrics.html)
        self.hardware_label.setVisible(bool(metrics.html))
        if change_width:
            self.restore_position()

    def fit_header(self, available_width: int) -> None:
        width = min(BASE_WIDTH, available_width)
        if self._hardware.width_sample:
            self.hardware_label.ensurePolished()
            font = QFont(self.hardware_label.font())
            font.setWeight(QFont.Weight.DemiBold)
            requested_metrics = QFontMetrics(font).horizontalAdvance(self._hardware.width_sample)
            gap = self._header.spacing()
            fps_width = self.fps_label.width() + gap if self.fps_label.text() else 0
            fixed_width = self.brand.sizeHint().width() + fps_width + gap + 2 * HORIZONTAL_PADDING
            metric_width = min(requested_metrics + 4, max(1, available_width - fixed_width))
            self.hardware_label.setFixedWidth(metric_width)
            width = min(available_width, max(width, fixed_width + metric_width))
        self.setFixedWidth(width)

    def toggle_hints(self) -> None:
        self.settings.hints_visible = not self.settings.hints_visible
        self.refresh()

    def toggle_visibility(self) -> None:
        self.settings.visible = not self.settings.visible
        self.refresh()

    def refresh(self) -> None:
        elapsed = monotonic() - self._started
        minutes, seconds = divmod(elapsed, 60)
        timestamp = f"{int(minutes):02d}:{seconds:04.1f}"

        color = "#e5e7eb"

        if self._state == AppState.RECORDING:
            title = f"REC   Запись   {timestamp}"
            details = "Ctrl+X  Сохранить\nF12  Отменить"
            color = "#f87171"

        elif self._state == AppState.PLAYING:
            title = f"PLAY   {self.playback_mode.label}   {timestamp}"
            if self.playback_cycle > 0:
                title += f"\nЦикл: {self.playback_cycle}"
            details = (
                "Ctrl+B / Ctrl+N  Остановить\n"
                "F12  Аварийная остановка\n"
                "Ctrl+Alt+V  Визуализация"
            )
            color = "#4ade80"

        elif self._state == AppState.SELECTING_MACRO:
            title = "Библиотека макросов"
            details = "Выберите сохранённую запись"
            color = "#93b4ed"

        elif self._state == AppState.CONFIGURING and self.settings_open:
            title = "Настройки"
            details = (
                "Изменение параметров"
            )
            color = "#93b4ed"

        elif self._state == AppState.CONFIGURING:
            title = "Положение оверлея"
            screen = self.screen()
            monitor = screen.name() if screen else "Unknown"
            details = (
                f"Монитор: {monitor}\n"
                "↑ ↓ ← →  Перемещение\n"
                "Shift + ↑ ↓ ← →  Ускорение\n"
                "Tab  Следующий монитор\n"
                "Enter  Применить и вернуться\n"
                "Esc  Отменить и вернуться"
            )
            color = "#93b4ed"

        elif self._state == AppState.STOPPING:
            title = "Остановка..."
            details = "Освобождение устройств ввода"
            color = "#fbbf24"

        elif self._state == AppState.ERROR:
            title = "Ошибка"
            details = "Подробности в журналах приложения"
            color = "#f87171"

        else:
            title = "AutoPress"

            if self.settings.hints_visible:
                details = (
                    "Ctrl+Alt+Space  Меню\n"
                    "Ctrl+X  Запись\n"
                    "Ctrl+B  Воспроизведение\n"
                    "Ctrl+N  Точное воспроизведение\n"
                    "Ctrl+M  Библиотека макросов\n"
                    "Ctrl+Alt+T  Таймер\n"
                    "Ctrl+Alt+A  Визуализировать историю\n"
                    "Ctrl+Alt+O  Настройки\n"
                    "Ctrl+Alt+H  Скрыть оверлей\n"
                    "Ctrl+Alt+V  Визуализация сценария\n"
                    "F12  Аварийная остановка\n"
                    "Ctrl+Alt+Esc  Аварийная остановка\n"
                    "Ctrl+Alt+Q  Выход\n"
                    "Ctrl+H  Свернуть подсказки"
                )
            else:
                details = "Ctrl+H  Показать подсказки"

        self.heading.setText(title)
        self.heading.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.heading.setVisible(title != "AutoPress")
        self.details.setText(details)

        self.adjustSize()

        active = self._state != AppState.IDLE and not self.settings_open
        self.setVisible(self.settings.visible or active)
