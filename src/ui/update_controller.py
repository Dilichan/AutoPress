import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from src.ui.update_dialog import UpdateDialog
from src.updates.download_manager import DownloadManager
from src.updates.github_client import DOWNLOAD_URL
from src.updates.install_request import request_installation
from src.updates.lifecycle import discard_update
from src.updates.models import ReleaseInfo
from src.updates.versioning import parse_version

logger = logging.getLogger("autopress.updates")


class UpdateController(QObject):
    def __init__(
        self,
        current_version: str,
        directory: Path,
        allow_download: bool = False,
        *,
        portable: bool = False,
        install_application: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()

        self.current_version = current_version
        self.allow_download = allow_download
        self.portable = portable
        self.install_application = install_application

        self.manager = DownloadManager(
            current_version,
            directory,
        )

        self.dialog: UpdateDialog | None = None
        self.downloaded_path: Path | None = None

        self._closed = False

        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    @property
    def active(self) -> bool:
        return self.dialog is not None or self.manager.busy

    def offer(self, release: ReleaseInfo) -> bool:
        if self._closed or self.active:
            return False

        self.downloaded_path = None

        dialog = UpdateDialog(
            release,
            self.current_version,
        )

        self.dialog = dialog

        dialog.update_button.clicked.connect(self.handle_update_action)
        if self.portable:
            dialog.set_portable(self.install_application is not None)
            dialog.install_button.clicked.connect(self.open_installation)
        dialog.finished.connect(self.finish_dialog)

        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

        return True

    def open_installation(self) -> None:
        if self.dialog is not None and self.install_application is not None:
            self.dialog.accept()
            self.install_application()

    def open_portable_download(self, dialog: UpdateDialog) -> None:
        version = ".".join(map(str, parse_version(dialog.release.version)))
        url = dialog.release.executable.url
        allowed = {f"{DOWNLOAD_URL}/{tag}/AutoPress.exe" for tag in (version, f"v{version}")}
        if url in allowed and QDesktopServices.openUrl(QUrl(url)):
            dialog.accept()
        else:
            dialog.status.setText("Не удалось открыть скачивание с официальной страницы AutoPress.")

    def start_download(self) -> None:
        dialog = self.dialog

        if dialog is None or self._closed or self.manager.busy:
            return

        if self.portable:
            self.open_portable_download(dialog)
            return

        if not self.allow_download:
            dialog.set_error(
                "Скачивание будет доступно после завершения настройки безопасной установки."
            )
            return

        try:
            if self.manager.start(dialog.release):
                dialog.set_downloading()

        except Exception:
            logger.exception("Unable to start update download")
            dialog.set_error("Не удалось начать скачивание.")

    def transfer_downloaded(self) -> Path:
        path = self.downloaded_path
        if path is None or self.manager.busy or self._closed:
            raise RuntimeError("No completed update available for transfer")
        self.downloaded_path = None
        return path

    def discard_downloaded(self) -> None:
        path = self.downloaded_path

        if path is None:
            return

        try:
            discard_update(path.name)
        except Exception:
            logger.exception("Unable to discard downloaded update")
        else:
            self.downloaded_path = None

    def finish_dialog(self, result: int) -> None:
        self.discard_downloaded()
        dialog = self.dialog
        self.dialog = None

        if self.manager.busy:
            self.manager.cancel()

        if dialog is not None:
            dialog.deleteLater()

    def poll(self) -> None:
        if self._closed:
            return

        dialog = self.dialog

        if dialog is not None and self.manager.busy:
            progress = self.manager.progress

            if progress.total > 0:
                dialog.set_progress(
                    progress.received,
                    progress.total,
                )

        result = self.manager.poll()

        if result is None:
            return

        if result.path is not None:
            self.downloaded_path = result.path

            if dialog is None:
                self.discard_downloaded()
                return

            if dialog is not None:
                dialog.set_ready()

            logger.info("Update download completed")

        elif result.cancelled:
            if dialog is not None:
                dialog.set_error("Скачивание отменено.")

        elif result.error is not None:
            if dialog is not None:
                dialog.set_error("Не удалось скачать обновление. Подробности в журнале.")

    def cancel(self) -> None:
        self.manager.cancel()

        if self.dialog is not None:
            self.dialog.reject()

    def close(self) -> None:
        self._closed = True
        self.timer.stop()
        self.cancel()
        self.manager.close()
        self.discard_downloaded()

    def handle_update_action(self) -> None:
        if self.portable and self.dialog is not None:
            self.open_portable_download(self.dialog)
        elif self.downloaded_path is not None:
            self.start_installation()
        else:
            self.start_download()

    def start_installation(self) -> None:
        dialog = self.dialog

        if dialog is None or self._closed or self.manager.busy:
            return

        if not self.allow_download or self.downloaded_path is None:
            return

        dialog.set_installing()
        dialog.repaint()

        try:
            package = self.transfer_downloaded()
            request_installation(package, dialog.release.version)
        except Exception:
            logger.exception("Unable to initiate update installation")
            dialog.set_install_error("Не удалось подготовить установку. Подробности в журнале.")
            return

        logger.info("Update installation authorized")
        QCoreApplication.quit()
