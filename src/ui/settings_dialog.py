from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.core.hotkeys import HotkeyAction
from src.storage.settings import ActivitySettings, AppSettings
from src.ui.hardware_metrics import HardwareMetricsSettings
from src.ui.value_slider import ValueSlider
from src.version import APP_VERSION


class SettingsDialog(QDialog):
    changed = Signal()
    position_reset = Signal()
    autostart_changed = Signal(bool)
    offer_installation_changed = Signal(bool)
    activity_requested = Signal()

    def __init__(self, settings: AppSettings) -> None:
        super().__init__()

        self.setWindowTitle(f"AutoPress {APP_VERSION} | Настройки")
        self.setMinimumWidth(460)
        self.setStyleSheet("""
            QDialog {
                background: #171b22;
                color: #e5e7eb;
                font-family: Segoe UI;
                font-size: 13px;
            }
            QLabel, QCheckBox {
                color: #e5e7eb;
            }
            QGroupBox {
                color: #93b4ed;
                font-weight: 600;
                border: 1px solid #343b46;
                border-radius: 8px;
                margin-top: 14px;
                padding: 14px 10px 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 5px;
            }
            QSlider::groove:horizontal {
                background: #343b46;
                height: 6px;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #93b4ed;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #93b4ed;
                width: 16px;
                margin: -5px 0;
                border-radius: 8px;
            }
            QSlider::handle:horizontal:hover {
                background: #c2d6f5;
            }
            QPushButton {
                background: #252c37;
                color: #e5e7eb;
                border: 1px solid #414b59;
                border-radius: 6px;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background: #343e4d;
            }
            QPushButton:pressed {
                background: #365784;
            }
            QCheckBox {
                spacing: 8px;
                padding: 3px 0;
            }
        """)
        self.edit_position = False
        self.installation_action: HotkeyAction | None = None

        dialog_layout = QVBoxLayout(self)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("""
            QScrollArea, QWidget#settingsContent { background: #171b22; }
            QScrollBar:vertical { background: #171b22; width: 8px; }
            QScrollBar::handle:vertical {
                background: #414b59; min-height: 24px; border-radius: 4px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: transparent;
            }
        """)
        content = QWidget()
        content.setObjectName("settingsContent")
        scroll.setWidget(content)
        dialog_layout.addWidget(scroll, 1)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        screen = self.screen()
        height = min(680, screen.availableGeometry().height() - 40) if screen else 680
        self.resize(520, height)

        application_group = QGroupBox("Приложение")
        application_layout = QVBoxLayout(application_group)

        self.autostart = QCheckBox("Запускать при входе в Windows")
        self.autostart.setEnabled(False)
        self.autostart.toggled.connect(self.autostart_changed.emit)

        application_layout.addWidget(self.autostart)

        self.installation_mode = QLabel()
        self.installation_mode.hide()
        application_layout.addWidget(self.installation_mode)

        self.offer_installation = QCheckBox("Предлагать установку при запуске Portable")
        self.offer_installation.toggled.connect(self.offer_installation_changed.emit)
        self.offer_installation.hide()
        application_layout.addWidget(self.offer_installation)

        self.install = QPushButton("Установить AutoPress")
        self.install.clicked.connect(
            lambda: self.request_installation(HotkeyAction.INSTALL_APPLICATION),
        )
        self.install.hide()
        application_layout.addWidget(self.install)

        self.uninstall = QPushButton("Удалить AutoPress")
        self.uninstall.clicked.connect(
            lambda: self.request_installation(HotkeyAction.UNINSTALL_APPLICATION),
        )
        self.uninstall.hide()
        application_layout.addWidget(self.uninstall)
        layout.addWidget(application_group)

        overlay_group = QGroupBox("Оверлей")
        overlay_layout = QFormLayout(overlay_group)

        self.opacity = ValueSlider(
            minimum=20,
            maximum=100,
            value=settings.overlay.opacity * 100,
            suffix=" %",
        )

        self.overlay_visible = QCheckBox("Показывать оверлей")
        self.overlay_visible.setChecked(settings.overlay.visible)

        self.hints_visible = QCheckBox("Показывать подсказки")
        self.hints_visible.setChecked(settings.overlay.hints_visible)

        move_button = QPushButton("Изменить положение")
        move_button.clicked.connect(self.request_position_edit)

        overlay_layout.addRow("Непрозрачность", self.opacity)
        overlay_layout.addRow(self.overlay_visible)
        overlay_layout.addRow(self.hints_visible)
        overlay_layout.addRow(move_button)

        layout.addWidget(overlay_group)

        playback_group = QGroupBox("Воспроизведение")
        playback_layout = QFormLayout(playback_group)

        self.position = ValueSlider(
            minimum=0,
            maximum=100,
            value=settings.position_variation_px,
            suffix=" px",
        )

        self.timing = ValueSlider(
            minimum=0,
            maximum=10000,
            value=settings.time_variation_percent,
            suffix=" %",
            scale=100,
        )

        self.repeat = QCheckBox("Циклическое воспроизведение")
        self.repeat.setChecked(settings.repeat_playback)

        self.scenario = QCheckBox("Визуализация сценария")
        self.scenario.setChecked(settings.scenario_visible)

        playback_layout.addRow("Отклонение координат", self.position)
        playback_layout.addRow("Отклонение времени", self.timing)
        playback_layout.addRow(self.repeat)
        playback_layout.addRow(self.scenario)

        layout.addWidget(playback_group)

        updates_group = QGroupBox("Обновления")
        updates_layout = QVBoxLayout(updates_group)

        self.auto_update = QCheckBox("Автоматически проверять обновления")
        self.auto_update.setChecked(settings.auto_check_updates)

        updates_layout.addWidget(self.auto_update)
        layout.addWidget(updates_group)

        self.hardware_metrics = HardwareMetricsSettings(
            settings.hardware_metrics, settings.fps_monitor_enabled,
        )
        self.hardware_metrics.changed.connect(self.notify_changed)
        layout.addWidget(self.hardware_metrics)

        activity = QGroupBox("История активности")
        activity_layout = QFormLayout(activity)
        self.activity_enabled = QCheckBox("Собирать локальную историю")
        self.activity_enabled.setChecked(settings.activity.enabled)
        self.activity_pause = QCheckBox("Приостановить запись")
        self.activity_pause.setChecked(settings.activity.paused)
        self.activity_days = QSpinBox()
        self.activity_days.setRange(1, 90)
        self.activity_days.setValue(settings.activity.retention_days)
        self.activity_excluded = QLineEdit(", ".join(settings.activity.exclusions))
        self.activity_excluded.setPlaceholderText("Например: browser.exe, messenger.exe")
        activity_status = QPushButton("Открыть историю и управление данными")
        activity_status.clicked.connect(self.activity_requested.emit)
        activity_layout.addRow(self.activity_enabled)
        activity_layout.addRow(self.activity_pause)
        activity_layout.addRow("Срок хранения, дней", self.activity_days)
        activity_layout.addRow("Исключённые EXE", self.activity_excluded)
        activity_layout.addRow(activity_status)
        layout.addWidget(activity)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Reset
        )

        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            "ОК"
        )
        reset = buttons.button(QDialogButtonBox.StandardButton.Reset)
        reset.setText(
            "Сбросить настройки"
        )
        reset.clicked.connect(self.reset_defaults)
        buttons.accepted.connect(self.accept)

        dialog_layout.addWidget(buttons)

        for control in (self.opacity, self.position, self.timing):
            control.slider.valueChanged.connect(self.notify_changed)

        for checkbox in (
            self.overlay_visible,
            self.hints_visible,
            self.repeat,
            self.scenario,
            self.auto_update,
            self.activity_enabled,
            self.activity_pause,
        ):
            checkbox.toggled.connect(self.notify_changed)
        self.activity_days.valueChanged.connect(self.notify_changed)
        self.activity_excluded.editingFinished.connect(self.notify_changed)

    def set_installation_state(
        self, *, installed: bool, can_install: bool, can_remove: bool, offer_on_startup: bool,
    ) -> None:
        self.installation_mode.setText("Режим Installed" if installed else "Режим Portable")
        self.installation_mode.show()
        self.install.setVisible(can_install)
        self.uninstall.setVisible(can_remove)
        self.offer_installation.setVisible(can_install)
        self.set_installation_preference(offer_on_startup)

    def set_installation_preference(self, enabled: bool) -> None:
        previous = self.offer_installation.blockSignals(True)
        try:
            self.offer_installation.setChecked(enabled)
        finally:
            self.offer_installation.blockSignals(previous)

    def request_installation(self, action: HotkeyAction) -> None:
        self.installation_action = action
        self.accept()

    def set_autostart_state(
        self,
        enabled: bool,
        available: bool,
        reason: str = "",
    ) -> None:
        previous = self.autostart.blockSignals(True)
        try:
            self.autostart.setChecked(enabled)
            self.autostart.setEnabled(available)
            self.autostart.setToolTip(reason)
        finally:
            self.autostart.blockSignals(previous)

    def notify_changed(self) -> None:
        self.changed.emit()

    def reset_defaults(self) -> None:
        answer = QMessageBox.question(
            self,
            "AutoPress",
            "Сбросить настройки?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        defaults = AppSettings()

        self.blockSignals(True)

        try:
            self.opacity.slider.setValue(
                round(defaults.overlay.opacity * 100)
            )
            self.position.slider.setValue(defaults.position_variation_px)
            self.timing.slider.setValue(
                round(defaults.time_variation_percent * 100)
            )

            self.overlay_visible.setChecked(defaults.overlay.visible)
            self.hints_visible.setChecked(defaults.overlay.hints_visible)
            self.repeat.setChecked(defaults.repeat_playback)
            self.scenario.setChecked(defaults.scenario_visible)
            self.auto_update.setChecked(defaults.auto_check_updates)
            self.hardware_metrics.fps.setChecked(defaults.fps_monitor_enabled)
            self.hardware_metrics.set_selection(defaults.hardware_metrics)
        finally:
            self.blockSignals(False)

        self.position_reset.emit()
        self.changed.emit()

    def request_position_edit(self) -> None:
        self.edit_position = True
        self.accept()

    def values(self, settings: AppSettings) -> AppSettings:
        updated = settings.model_copy(deep=True)

        updated.overlay.opacity = self.opacity.value() / 100
        updated.overlay.visible = self.overlay_visible.isChecked()
        updated.overlay.hints_visible = self.hints_visible.isChecked()

        updated.position_variation_px = int(self.position.value())
        updated.time_variation_percent = self.timing.value()
        updated.repeat_playback = self.repeat.isChecked()
        updated.scenario_visible = self.scenario.isChecked()
        updated.auto_check_updates = self.auto_update.isChecked()
        updated.fps_monitor_enabled = self.hardware_metrics.fps.isChecked()
        updated.hardware_metrics = self.hardware_metrics.selected
        updated.activity = ActivitySettings(
            enabled=self.activity_enabled.isChecked(), paused=self.activity_pause.isChecked(),
            retention_days=self.activity_days.value(), exclusions=[
                name.strip().casefold() for name in self.activity_excluded.text().split(",")
                if name.strip()
            ][:100],
        )

        return updated
