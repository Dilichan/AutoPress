from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout


class InstallationDialog(QDialog):
    cancellation_requested = Signal()

    def __init__(self, offer_on_startup: bool) -> None:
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
        layout.addWidget(explanation)

        self.skip_offer = QCheckBox("Больше не спрашивать")
        self.skip_offer.setChecked(not offer_on_startup)
        layout.addWidget(self.skip_offer)

        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.continue_button = QPushButton("Продолжить без установки")
        self.continue_button.clicked.connect(self.reject)
        self.install_button = QPushButton("Установить AutoPress")
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.continue_button)
        buttons.addWidget(self.install_button)
        layout.addLayout(buttons)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.skip_offer.setEnabled(not busy)
        self.install_button.setEnabled(not busy)
        self.continue_button.setEnabled(True)
        self.continue_button.setText("Отмена" if busy else "Продолжить без установки")
        self.status.setText("Проверка подписи и установка…" if busy else "")

    def reject(self) -> None:
        if self.busy:
            self.status.setText("Отмена установки…")
            self.continue_button.setEnabled(False)
            self.cancellation_requested.emit()
        else:
            super().reject()
