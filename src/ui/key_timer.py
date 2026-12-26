from collections.abc import Callable
from time import monotonic

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
)

from src.backends.desktop_context import DesktopContext
from src.backends.keyboard_state import modifiers_pressed
from src.backends.sendinput import SendInputBackend
from src.backends.winapi import user32
from src.core.events import KeyboardEvent
from src.core.key_timer import KEYS, KeyTimer, format_countdown
from src.storage.settings import KeyTimerSettings


class TimerDialog(QDialog):
    def __init__(self, settings: KeyTimerSettings) -> None:
        super().__init__()
        self.setWindowTitle("AutoPress — Таймер")
        self.setStyleSheet("QDialog { background: #171b22; } QLabel, QCheckBox { color: #e5e7eb; }")
        layout = QFormLayout(self)
        self.mode = QComboBox()
        self.mode.addItems(["Часы и минуты", "Секунды"])
        self.mode.setCurrentIndex(int(settings.seconds_only))
        self.hours, self.minutes, self.seconds = QSpinBox(), QSpinBox(), QSpinBox()
        for field, maximum, value in (
            (self.hours, 999, settings.hours), (self.minutes, 59, settings.minutes),
            (self.seconds, 99_999_999, settings.seconds),
        ):
            field.setRange(0, maximum)
            field.setValue(value)
        layout.addRow("Единицы", self.mode)
        layout.addRow("Часы", self.hours)
        layout.addRow("Минуты", self.minutes)
        layout.addRow("Секунды", self.seconds)
        self.key = QComboBox()
        self.key.addItems(list(KEYS))
        self.key.setCurrentText(settings.key if settings.key in KEYS else "Enter")
        layout.addRow("Клавиша", self.key)
        self.hide_on_start = QCheckBox("Скрыть окно после запуска")
        self.hide_on_start.setChecked(settings.hide_on_start)
        layout.addRow(self.hide_on_start)
        self.target = QLabel()
        layout.addRow("Окно назначения", self.target)
        self.clock = QLabel("00:00:00")
        self.clock.setStyleSheet("font-size: 28px; font-weight: 600; color: #5d83c3")
        layout.addRow(self.clock)
        self.start = QPushButton("Старт")
        self.stop = QPushButton("Стоп")
        close = QPushButton("Скрыть")
        close.clicked.connect(self.hide)
        buttons = QHBoxLayout()
        for button in (self.start, self.stop, close):
            buttons.addWidget(button)
        layout.addRow(buttons)
        self.mode.currentIndexChanged.connect(lambda: self.running(False))
        self.running(False)

    def running(self, active: bool) -> None:
        seconds_only = self.mode.currentIndex() == 1
        for field in (self.mode, self.key, self.hide_on_start, self.start):
            field.setEnabled(not active)
        self.hours.setEnabled(not active and not seconds_only)
        self.minutes.setEnabled(not active and not seconds_only)
        self.seconds.setEnabled(not active and seconds_only)
        self.stop.setEnabled(active)

    def values(self) -> KeyTimerSettings:
        return KeyTimerSettings(
            hours=self.hours.value(), minutes=self.minutes.value(), seconds=self.seconds.value(),
            seconds_only=self.mode.currentIndex() == 1, key=self.key.currentText(),
            hide_on_start=self.hide_on_start.isChecked(),
        )


class KeyTimerController(QObject):
    changed = Signal(str)

    def __init__(
        self, settings: KeyTimerSettings, desktop: DesktopContext,
        available: Callable[[], bool], save: Callable[[KeyTimerSettings], None],
        notify: Callable[[str, str], None],
    ) -> None:
        super().__init__()
        self.model = KeyTimer()
        self.desktop, self.available, self.save, self.notify = desktop, available, save, notify
        self.settings = settings
        self.dialog: TimerDialog | None = None
        self.ticker = QTimer(self)
        self.ticker.setInterval(200)
        self.ticker.timeout.connect(self.tick)
        self.backend = SendInputBackend()
        self._countdown = ""

    def open(self) -> None:
        if self.dialog is None:
            self.dialog = TimerDialog(self.settings)
            self.dialog.start.clicked.connect(self.start)
            self.dialog.stop.clicked.connect(self.cancel)
        target = self.model.target or self.desktop.last_external
        self.dialog.target.setText(getattr(target, "executable", "Недоступно"))
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def start(self) -> None:
        if self.dialog is None:
            return
        values = self.dialog.values()
        target = self.desktop.last_external
        seconds = values.seconds if values.seconds_only else (
            values.hours * 3600 + values.minutes * 60
        )
        if not seconds or target is None or not self.desktop.interactive() or not self.available():
            self.notify("Таймер", "Укажите время и сначала активируйте окно назначения.")
            return
        try:
            self.save(values)
        except OSError:
            self.notify("Таймер", "Не удалось сохранить параметры таймера.")
            return
        self.settings = values
        self.model.start(seconds, KEYS[values.key], target, monotonic())
        self.dialog.running(True)
        if values.hide_on_start:
            self.dialog.hide()
        self.ticker.start()
        self.update_countdown(format_countdown(seconds))

    def update_countdown(self, value: str) -> None:
        if value == self._countdown:
            return
        self._countdown = value
        if self.dialog is not None:
            self.dialog.clock.setText(value or "00:00:00")
        self.changed.emit(value)

    def cancel(self) -> None:
        self.model.cancel()
        self.ticker.stop()
        if self.dialog is not None:
            self.dialog.running(False)
        self.update_countdown("")

    def tick(self) -> None:
        self.desktop.refresh()
        target = self.model.target
        remaining, status = self.model.tick(
            monotonic(), self.desktop.current, own_window=self.desktop.own_window,
            safe=self.available() and self.desktop.interactive(),
        )
        if status == "running":
            self.update_countdown(format_countdown(remaining))
            return
        self.cancel()
        if status == "ready":
            vk = self.model.key
            if modifiers_pressed() or user32.GetAsyncKeyState(vk) & 0x8000:
                self.notify("Таймер отменён", "Удерживается выбранная клавиша или модификатор.")
                return
            key = KeyboardEvent(time=0, vk=vk, scan=0, extended=0x21 <= vk <= 0x2E, pressed=True)
            self.desktop.refresh()
            if (self.desktop.current != target or not self.available()
                    or not self.desktop.interactive()):
                self.notify("Таймер отменён", "Изменилось окно назначения или состояние Windows.")
                return
            try:
                self.backend.tap_key(key)
            except OSError:
                self.notify("Таймер", "Windows не приняла нажатие клавиши.")
            else:
                self.notify("Таймер завершён", f"Отправлена клавиша {self.settings.key}.")
        elif status == "cancelled":
            self.notify("Таймер отменён", "Изменилось окно назначения или состояние Windows.")

    def close(self) -> None:
        self.cancel()
        try:
            self.backend.release_all()
        except ExceptionGroup:
            self.notify("Таймер", "Не удалось подтвердить отпускание клавиши.")
