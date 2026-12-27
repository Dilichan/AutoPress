from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from src.updates.installation_options import InstallationOptions


class InstallationDialog(QDialog):
    cancellation_requested = Signal()

    def __init__(self, offer_on_startup: bool, *, existing: bool = False) -> None:
        super().__init__()
        self.busy = False
        self.setWindowTitle("Установка AutoPress")
        self.setMinimumWidth(460)
        self.setModal(True)

        layout = QVBoxLayout(self)
        explanation = QLabel(
            "Установите AutoPress в Program Files, чтобы включить защищённые обновления, "
            "откат версии и автозапуск Windows. Макросы и настройки сохраняются."
        )
        explanation.setWordWrap(True)
        if existing:
            explanation.setText(
                "AutoPress уже установлен. Откройте установленное приложение для обновления."
            )
        layout.addWidget(explanation)

        self.start_menu = QCheckBox("Создать ярлык в меню «Пуск»")
        self.desktop = QCheckBox("Создать ярлык на рабочем столе")
        self.autostart = QCheckBox("Запускать при входе в Windows")
        self.start_menu.setChecked(not existing)
        for option in (self.start_menu, self.desktop, self.autostart):
            layout.addWidget(option)
            option.setVisible(not existing)

        self.skip_offer = QCheckBox("Больше не спрашивать")
        self.skip_offer.setChecked(not offer_on_startup)
        layout.addWidget(self.skip_offer)

        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.continue_button = QPushButton("Продолжить без установки")
        self.continue_button.clicked.connect(self.reject)
        self.install_button = QPushButton("Установить AutoPress")
        if existing:
            self.install_button.setText("Открыть установленный AutoPress")
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.continue_button)
        buttons.addWidget(self.install_button)
        layout.addLayout(buttons)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.skip_offer.setEnabled(not busy)
        self.install_button.setEnabled(not busy)
        for option in (self.start_menu, self.desktop, self.autostart):
            option.setEnabled(not busy)
        self.continue_button.setEnabled(True)
        self.continue_button.setText("Отмена" if busy else "Продолжить без установки")
        self.status.setText("Проверка подписи и установка…" if busy else "")

    def options(self) -> InstallationOptions:
        options = InstallationOptions.NONE
        for checkbox, flag in (
            (self.start_menu, InstallationOptions.START_MENU),
            (self.desktop, InstallationOptions.DESKTOP),
            (self.autostart, InstallationOptions.AUTOSTART),
        ):
            if checkbox.isChecked():
                options |= flag
        return options

    def reject(self) -> None:
        if self.busy:
            self.status.setText("Отмена установки…")
            self.continue_button.setEnabled(False)
            self.cancellation_requested.emit()
        else:
            super().reject()
