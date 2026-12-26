from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from src.core.hotkeys import HotkeyAction
from src.core.state import AppState
from src.ui.licenses_dialog import LicensesDialog
from src.version import APP_VERSION

STATE_COLORS = {
    AppState.IDLE: "#94a3b8",
    AppState.RECORDING: "#ef4444",
    AppState.PLAYING: "#22c55e",
    AppState.STOPPING: "#eab308",
    AppState.ERROR: "#f97316",
}

STATE_LABELS = {
    AppState.IDLE: "Ожидание",
    AppState.RECORDING: "Запись",
    AppState.PLAYING: "Воспроизведение",
    AppState.STOPPING: "Остановка",
    AppState.ERROR: "Ошибка",
    AppState.CONFIGURING: "Настройка",
    AppState.SELECTING_MACRO: "Выбор макроса",
}


def make_icon(color: str) -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#202630"))
    painter.drawRoundedRect(2, 2, 60, 60, 14, 14)

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(color), 4))
    painter.drawRoundedRect(19, 11, 26, 42, 13, 13)
    painter.drawLine(32, 12, 32, 28)
    painter.drawLine(19, 29, 45, 29)

    painter.end()

    return QIcon(pixmap)


class ApplicationTray(QObject):
    def __init__(
        self,
        callback: Callable[[HotkeyAction], None],
        recordings: Path,
    ) -> None:
        super().__init__()

        self.callback = callback
        self.recordings = recordings

        self.tray = QSystemTrayIcon(self)
        self.menu = QMenu()

        version = self.menu.addAction(f"AutoPress {APP_VERSION}")
        version.setEnabled(False)

        self.status = self.menu.addAction("Ожидание")
        self.status.setEnabled(False)

        self.menu.addSeparator()

        self.library = self.menu.addAction("Библиотека макросов")
        self.library.triggered.connect(lambda: callback(HotkeyAction.MACROS))

        self.timer_action = self.menu.addAction("Таймер (Ctrl+Alt+T)")
        self.timer_action.triggered.connect(lambda: callback(HotkeyAction.KEY_TIMER))
        self.cancel_timer = self.menu.addAction("Отменить таймер")
        self.cancel_timer.setVisible(False)
        self.cancel_timer.triggered.connect(lambda: callback(HotkeyAction.CANCEL_KEY_TIMER))

        self.history_action = self.menu.addAction("Визуализировать историю (Ctrl+Alt+A)")
        self.history_action.triggered.connect(lambda: callback(HotkeyAction.ACTIVITY_HISTORY))

        self.visibility = self.menu.addAction("Показать / скрыть оверлей")
        self.visibility.triggered.connect(lambda: callback(HotkeyAction.OVERLAY_VISIBILITY))

        self.scenario = self.menu.addAction("Визуализация сценария (Ctrl+Alt+V)")
        self.scenario.setCheckable(True)
        self.scenario.triggered.connect(lambda: callback(HotkeyAction.SCENARIO_VISIBILITY))

        self.configuration = self.menu.addAction("Настройки")
        self.configuration.triggered.connect(lambda: callback(HotkeyAction.OVERLAY_SETTINGS))

        folder = self.menu.addAction("Открыть папку записей")
        folder.triggered.connect(self.open_recordings)

        logs = self.menu.addAction("Открыть папку журналов")
        logs.triggered.connect(self.open_logs)

        self.menu.addSeparator()

        self.menu.addSeparator()

        self.check_updates = self.menu.addAction("Проверить обновления")
        self.check_updates.triggered.connect(lambda: callback(HotkeyAction.CHECK_UPDATES))

        self.auto_update = self.menu.addAction("Автоматически проверять обновления")
        self.auto_update.setCheckable(True)
        self.auto_update.triggered.connect(lambda: callback(HotkeyAction.TOGGLE_AUTO_UPDATE))

        self.install = self.menu.addAction("Установить AutoPress")
        self.install.triggered.connect(lambda: callback(HotkeyAction.INSTALL_APPLICATION))
        self.uninstall = self.menu.addAction("Удалить AutoPress")
        self.uninstall.triggered.connect(lambda: callback(HotkeyAction.UNINSTALL_APPLICATION))
        self.set_installation_actions(can_install=False, can_remove=False)

        self.stop = self.menu.addAction("Аварийная остановка")
        self.stop.triggered.connect(lambda: callback(HotkeyAction.EMERGENCY_STOP))

        licenses = self.menu.addAction("Лицензии")
        licenses.triggered.connect(self.open_licenses)

        exit_action = self.menu.addAction("Выход")
        exit_action.triggered.connect(lambda: callback(HotkeyAction.EXIT))

        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.on_activated)

        self.set_state(AppState.IDLE)

    def set_auto_update(self, enabled: bool) -> None:
        self.auto_update.setChecked(enabled)

    def set_installation_actions(self, *, can_install: bool, can_remove: bool) -> None:
        self.install.setVisible(can_install)
        self.uninstall.setVisible(can_remove)

    def set_update_busy(self, busy: bool) -> None:
        self.check_updates.setText("Проверка обновлений..." if busy else "Проверить обновления")

    def notify(self, title: str, message: str) -> None:
        self.tray.showMessage(
            title,
            message,
            QSystemTrayIcon.MessageIcon.Information,
            10000,
        )

    def set_scenario_visible(self, visible: bool) -> None:
        self.scenario.setChecked(visible)

    def set_history_replay(self, active: bool) -> None:
        text = "Остановить просмотр истории" if active else "Визуализировать историю"
        self.history_action.setText(f"{text} (Ctrl+Alt+A)")

    def show(self) -> None:
        self.tray.show()

    def close(self) -> None:
        self.tray.hide()

    def open_licenses(self) -> None:
        dialog = LicensesDialog()
        dialog.exec()

    def open_logs(self) -> None:
        directory = self.recordings.parent / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory.resolve())))

    def open_recordings(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.recordings.resolve())))

    def on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.callback(HotkeyAction.MACROS)

    def set_state(self, state: AppState) -> None:
        label = STATE_LABELS.get(state, state.value)
        color = STATE_COLORS.get(state, "#60a5fa")

        self.tray.setIcon(make_icon(color))
        self.tray.setToolTip(f"AutoPress {APP_VERSION}\n{label}")
        self.status.setText(f"Состояние: {label}")

        idle = state == AppState.IDLE

        self.check_updates.setEnabled(idle)
        self.auto_update.setEnabled(idle)
        self.install.setEnabled(idle)
        self.uninstall.setEnabled(idle)
        self.library.setEnabled(idle)
        self.configuration.setEnabled(idle)
        self.visibility.setEnabled(idle)
        self.scenario.setEnabled(state in (AppState.IDLE, AppState.PLAYING, AppState.STOPPING))

        self.stop.setEnabled(
            state
            in (
                AppState.RECORDING,
                AppState.PLAYING,
                AppState.CONFIGURING,
                AppState.SELECTING_MACRO,
            )
        )
