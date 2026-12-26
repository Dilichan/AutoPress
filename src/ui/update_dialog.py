from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from src.updates.models import ReleaseInfo


class UpdateDialog(QDialog):
    def __init__(
        self,
        release: ReleaseInfo,
        current_version: str,
    ) -> None:
        super().__init__()

        self.release = release

        self.setWindowTitle("Обновление AutoPress")
        self.setMinimumWidth(440)
        self.resize(460, 340)

        self.setWindowFlag(
            Qt.WindowType.WindowStaysOnTopHint,
            True,
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        self.heading = QLabel("Доступно обновление")
        self.heading.setStyleSheet("font-size: 20px; font-weight: bold;")

        layout.addWidget(self.heading)

        versions = QLabel(f"Текущая версия: {current_version}\nНовая версия: {release.version}")

        versions.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(versions)

        layout.addWidget(QLabel("Что нового"))

        self.notes = QTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setPlainText(release.notes or "Описание обновления отсутствует.")
        layout.addWidget(self.notes)

        size = release.executable.size / (1024 * 1024)

        self.status = QLabel(f"Размер обновления: {size:.1f} МБ")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.hide()

        layout.addWidget(self.progress)

        buttons = QHBoxLayout()
        buttons.addStretch()

        self.later_button = QPushButton("Позже")
        self.update_button = QPushButton("Обновить")
        self.install_button = QPushButton("Установить AutoPress")
        self.install_button.hide()

        self.later_button.clicked.connect(self.reject)

        buttons.addWidget(self.later_button)
        buttons.addWidget(self.install_button)
        buttons.addWidget(self.update_button)

        layout.addLayout(buttons)

    def set_portable(self, can_install: bool) -> None:
        self.status.setText(
            "Скачайте новую версию с GitHub и вручную замените AutoPress.exe после выхода. "
            "Защищённая установка позволяет обновляться из приложения."
        )
        self.update_button.setText("Скачать с GitHub")
        self.install_button.setVisible(can_install)

    def set_downloading(self) -> None:
        self.heading.setText("Скачивание обновления")
        self.status.setText("Проверка подписи обновления...")
        self.progress.setRange(0, 0)
        self.progress.show()
        self.update_button.setEnabled(False)
        self.later_button.setText("Отмена")

    def set_progress(self, received: int, total: int) -> None:
        if total <= 0:
            return

        percent = min(100, int(received * 100 / total))

        self.progress.setRange(0, 100)
        self.progress.setValue(percent)

        downloaded = received / (1024 * 1024)
        size = total / (1024 * 1024)

        self.status.setText(f"Подпись проверена. Скачано: {downloaded:.1f} из {size:.1f} МБ")

    def set_ready(self) -> None:
        self.heading.setText("Обновление загружено")
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self.status.setText("Подпись и целостность файла подтверждены.")
        self.update_button.setText("Установить")
        self.update_button.setEnabled(True)
        self.later_button.setText("Закрыть")

    def set_error(self, message: str) -> None:
        self.heading.setText("Ошибка обновления")
        self.status.setText(message)
        self.progress.hide()
        self.update_button.setText("Повторить")
        self.update_button.setEnabled(True)
        self.later_button.setText("Закрыть")

    def set_installing(self) -> None:
        self.heading.setText("Подготовка установки")
        self.status.setText("Подготовка резервной копии и запуск помощника...")
        self.progress.setRange(0, 0)
        self.progress.show()
        self.update_button.setEnabled(False)
        self.later_button.setEnabled(False)

    def set_install_error(self, message: str) -> None:
        self.set_error(message)
        self.update_button.setEnabled(False)
        self.later_button.setEnabled(True)
