from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from src.ui.update_dialog import UpdateDialog
from src.updates.models import ReleaseAsset, ReleaseInfo


def main() -> None:
    app = QApplication([])

    release = ReleaseInfo(
        version="0.4.0",
        title="AutoPress 0.4.0",
        notes=(
            "Демонстрационный релиз\n\n"
            "- Улучшение стабильности приложения\n"
            "- Автоматическая проверка обновлений\n"
            "- Криптографическая проверка файлов\n"
            "- Исправление ошибок"
        ),
        executable=ReleaseAsset("AutoPress.exe", "", 45 * 1024 * 1024),
        manifest=ReleaseAsset("update.json", "", 256),
        signature=ReleaseAsset("update.sig", "", 64),
    )

    dialog = UpdateDialog(release, "0.3.0")

    timer = QTimer(dialog)
    timer.setInterval(100)

    progress = 0

    def tick() -> None:
        nonlocal progress

        progress += 2

        dialog.set_progress(
            progress * release.executable.size // 100,
            release.executable.size,
        )

        if progress >= 100:
            timer.stop()
            dialog.set_ready()

    def start() -> None:
        dialog.set_downloading()
        timer.start()

    dialog.update_button.clicked.connect(start)
    dialog.finished.connect(lambda _: timer.stop())

    dialog.show()
    app.exec()


if __name__ == "__main__":
    main()
