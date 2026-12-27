from collections.abc import Callable, Mapping, Sequence
from html import escape
from math import ceil
from time import monotonic

from PySide6.QtCore import QEasingCurve, QRect, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QKeyEvent, QResizeEvent, QScreen, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLayout,
    QVBoxLayout,
    QWidget,
)

from src.core.hardware_metrics import HardwareMetric, HardwareReading
from src.core.playback_mode import PlaybackMode
from src.core.state import AppState
from src.storage.settings import OverlaySettings
from src.ui.hardware_metrics import HeaderMetrics, header_metrics

HORIZONTAL_PADDING = 14
FPS_WIDTH_SAMPLE = "9999 FPS"
PANEL_STYLE = """
    QWidget#panel {
        background-color: #171b22;
        border: 1px solid #343b46;
        %s
    }
    QLabel {
        color: #e5e7eb;
        background: transparent;
        border: none;
        font-family: Segoe UI;
        font-size: 13px;
    }
"""


def panel_radii(bounds: QRect, area: QRect) -> tuple[int, int, int, int]:
    left, right = bounds.left() == area.left(), bounds.right() == area.right()
    top, bottom = bounds.top() == area.top(), bounds.bottom() == area.bottom()
    return (0 if left or top else 10, 0 if right or top else 10,
            0 if right or bottom else 10, 0 if left or bottom else 10)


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
        self._playback_waiting = False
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
        self._radii = (10, 10, 10, 10)
        self.panel.setStyleSheet(PANEL_STYLE % "border-radius: 10px;")

        self.heading = QLabel()
        self.brand = QLabel("AutoPress")
        self.brand.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.brand.setStyleSheet("font-weight: 600;")
        self.fps_label = QLabel()
        self.fps_label.setTextFormat(Qt.TextFormat.RichText)
        self.fps_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.fps_label.setStyleSheet("color: #93b4ed; font-weight: 600;")
        self.fps_label.hide()
        self._fps_text = ""
        self.hardware_label = QLabel()
        self.hardware_label.setTextFormat(Qt.TextFormat.RichText)
        self.hardware_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.hardware_label.setWordWrap(True)
        self.hardware_label.hide()
        self._header = QHBoxLayout()
        self._header.setSpacing(9)
        self._header.addWidget(self.brand)
        self._header.addWidget(self.fps_label)
        self._header.addWidget(self.hardware_label)
        self._header.addStretch(1)
        self._hardware = HeaderMetrics("", "")
        self._hardware_width = 0
        self.timer_label = QLabel()
        self.timer_label.hide()

        self.selected_label = QLabel()
        self.selected_label.setTextFormat(Qt.TextFormat.PlainText)
        self.selected_label.setWordWrap(True)
        self.selected_label.setStyleSheet("color: #93b4ed; font-weight: 500;")
        self.selected_label.hide()
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.secondary_hints = QLabel()
        self.secondary_hints.setWordWrap(True)
        self.secondary_hints.setStyleSheet("font-size: 11px;")
        self.secondary_hints.hide()
        self._details_layout: tuple[str, str, int] | None = None

        content = QVBoxLayout(self.panel)
        content.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        content.setContentsMargins(HORIZONTAL_PADDING, 10, HORIZONTAL_PADDING, 10)
        content.setSpacing(6)
        content.addLayout(self._header)
        content.addWidget(self.heading)
        content.addWidget(self.selected_label)
        content.addWidget(self.timer_label)
        content.addWidget(self.details)
        content.addWidget(self.secondary_hints)
        content.addStretch(1)
        self._content = content

        self.setMinimumHeight(1)
        self._target_height = 0
        self._keep_bottom_edge = False
        self._height_transition = QVariantAnimation(self)
        self._height_transition.setDuration(280)
        self._height_transition.setEasingCurve(QEasingCurve.Type.OutExpo)
        self._height_transition.valueChanged.connect(self._set_panel_height)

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
        self._sync_layout()
        self._place_panel(area)

    def _place_panel(
        self, area: QRect, *, height: int | None = None, keep_bottom: bool = False,
    ) -> None:
        height = self.height() if height is None else height
        x = self.settings.x
        y = self.settings.y

        if x is None:
            x = area.right() - self.width() - 15

        if y is None:
            y = area.top() + 16
        if keep_bottom:
            y = area.bottom() - height + 1

        x = max(
            area.left(),
            min(x, area.right() - self.width() + 1),
        )
        y = max(
            area.top(),
            min(y, area.bottom() - height + 1),
        )

        self.setGeometry(x, y, self.width(), height)
        radii = panel_radii(self.geometry(), area)
        if radii != self._radii:
            self._radii = radii
            corners = ("top-left", "top-right", "bottom-right", "bottom-left")
            borders = " ".join(
                f"border-{corner}-radius: {radius}px;"
                for corner, radius in zip(corners, radii, strict=True)
            )
            self.panel.setStyleSheet(PANEL_STYLE % borders)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # Let the native window animate below the content's minimum height.
        self.panel.setGeometry(self.rect())

    def set_state(self, state: AppState, *, playback_waiting: bool = False) -> None:
        if state != self._state or playback_waiting != self._playback_waiting:
            self._state = state
            self._playback_waiting = playback_waiting
            self._started = monotonic()

        self.refresh()

    def set_selected_macro(self, name: str | None) -> None:
        text = name or ""
        if self.selected_label.text() == text:
            return
        self.selected_label.setText(text)
        self._update_selected_macro_visibility()
        self._sync_layout()

    def _update_selected_macro_visibility(self) -> None:
        self.selected_label.setVisible(
            bool(self.selected_label.text())
            and (self._state != AppState.IDLE or self.settings.hints_visible)
        )

    def set_fps(self, value: str) -> None:
        if self._fps_text != value:
            previous_width = self._reserved_fps_width()
            self._fps_text = value
            number = escape(value.removesuffix(" FPS"))
            self.fps_label.setText(
                f'{number} <span style="color:#e5e7eb">FPS</span>' if value else ""
            )
            self.fps_label.setVisible(bool(value))
            if self._reserved_fps_width() != previous_width:
                self.restore_position()

    def _reserved_fps_width(self) -> int:
        if not self._fps_text:
            return 0
        self.fps_label.ensurePolished()
        font = self.fps_label.fontMetrics()
        return max(font.horizontalAdvance(FPS_WIDTH_SAMPLE), self.fps_label.sizeHint().width())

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
            self.hardware_label.ensurePolished()
            text = QTextDocument()
            text.setDefaultFont(self.hardware_label.font())
            text.setDocumentMargin(0)
            text.setHtml(metrics.html)
            self._hardware_width = ceil(text.idealWidth()) + 4 if metrics.html else 0
            self.restore_position()

    def _fit_width(self, available_width: int) -> None:
        fps_width = self._reserved_fps_width()
        header_width = self.brand.sizeHint().width()
        gap = self._header.spacing()
        if fps_width:
            self.fps_label.setFixedWidth(fps_width)
            header_width += gap + fps_width
        if self._hardware_width:
            header_width += gap
            remaining_width = max(1, available_width - header_width - 2 * HORIZONTAL_PADDING)
            metric_width = min(self._hardware_width, remaining_width)
            self.hardware_label.setFixedWidth(metric_width)
            header_width += metric_width

        body_width = max(
            (label.fontMetrics().horizontalAdvance(line)
             for label in (self.heading, self.selected_label, self.timer_label,
                           self.details, self.secondary_hints)
             if not label.isHidden()
             for line in label.text().splitlines()),
            default=0,
        )
        width = min(available_width, max(header_width, body_width) + 2 * HORIZONTAL_PADDING)
        if width != self.width():
            self.setFixedWidth(width)

    def _sync_layout(self, *, animate: bool = False) -> None:
        screen = self.target_screen()
        old_width = self.width()
        if screen is not None:
            self._fit_width(screen.availableGeometry().width())
        content_width = max(1, self.width() - 2 * HORIZONTAL_PADDING)
        details_layout = self.details.text(), self.secondary_hints.text(), content_width
        if details_layout != self._details_layout:
            self._details_layout = details_layout
            # QLabel's height-for-width respects its previous height limits.
            for label in (self.details, self.secondary_hints):
                label.setMinimumHeight(0)
                label.setMaximumHeight(16777215)
                label.setFixedHeight(max(0, label.heightForWidth(content_width)))
        height = self._content.totalHeightForWidth(self.width())
        if height < 0:
            height = self._content.sizeHint().height()
        if height == self._target_height:
            if self.width() != old_width and screen is not None:
                self._place_panel(screen.availableGeometry())
            return

        self._height_transition.stop()
        self._target_height = height
        self._keep_bottom_edge = (
            self.isVisible() and screen is not None
            and self.geometry().bottom() == screen.availableGeometry().bottom()
        )
        if animate and self.isVisible():
            self._height_transition.setStartValue(self.height())
            self._height_transition.setEndValue(height)
            self._height_transition.start()
        else:
            self._set_panel_height(height)

    def _set_panel_height(self, height: int) -> None:
        screen = self.target_screen()
        if screen is not None:
            self._place_panel(
                screen.availableGeometry(), height=height, keep_bottom=self._keep_bottom_edge,
            )
        else:
            self.resize(self.width(), height)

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
        secondary = ""

        if self._state == AppState.RECORDING:
            title = f"REC   Запись   {timestamp}"
            details = "Ctrl+X  Сохранить\nF12  Отменить"
            color = "#f87171"

        elif self._state == AppState.PLAYING and self._playback_waiting:
            title = "Подготовка воспроизведения"
            details = "Отпустите Ctrl / Alt / Shift / Win для запуска\nF12  Отменить"
            color = "#fbbf24"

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
                    "Ctrl+X  Запись\n"
                    "Ctrl+B  Воспроизведение\n"
                    "Ctrl+N  Точное воспроизведение\n"
                    "Ctrl+Alt+T  Таймер\n"
                    "Ctrl+Alt+V  Визуализация сценария"
                )
                secondary = (
                    "Ctrl+M  Библиотека макросов\n"
                    "Ctrl+Alt+O  Настройки\n"
                    "Ctrl+Alt+Space  Меню\n"
                    "Ctrl+Alt+H  Скрыть оверлей\n"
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
        self.secondary_hints.setText(secondary)
        self.secondary_hints.setVisible(bool(secondary))
        self._update_selected_macro_visibility()
        self._sync_layout(animate=True)

        active = self._state != AppState.IDLE and not self.settings_open
        self.setVisible(self.settings.visible or active)
