import logging
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from subprocess import Popen
from threading import Event
from urllib.error import URLError

from PySide6.QtCore import QCoreApplication, QObject, QTimer
from PySide6.QtWidgets import QMessageBox

from src.storage.settings import InstallationPreferences, InstallationPreferencesStorage
from src.ui.installation_dialog import InstallationDialog
from src.updates.downloader import DownloadCancelled
from src.updates.first_install import install_and_launch, managed_executable
from src.updates.removal import request_removal

logger = logging.getLogger("autopress.updates")


class InstallationController(QObject):
    def __init__(self, root: Path, *, can_install: bool, can_remove: bool) -> None:
        super().__init__()
        self.can_install = can_install
        self.can_remove = can_remove
        self.dialog: InstallationDialog | None = None
        self.preferences_store = InstallationPreferencesStorage(root / "installation.json")
        try:
            self.preferences = self.preferences_store.load()
        except (OSError, ValueError):
            logger.exception("Unable to read installation preferences")
            self.preferences = InstallationPreferences()

        self._closed = False
        self._removing = False
        self._cancel = Event()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="autopress-install")
        self._operation: Future[Popen[bytes]] | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self.poll)

    @property
    def active(self) -> bool:
        return self.dialog is not None or self._operation is not None or self._removing

    def offer_at_startup(self, arguments: list[str]) -> None:
        if not arguments and self.preferences.offer_installation:
            self.offer()

    def offer(self) -> None:
        if not self.can_install or self.active or self._closed:
            return

        try:
            existing = managed_executable().is_file()
        except OSError:
            logger.exception("Unable to check the managed installation path")
            existing = False
        dialog = InstallationDialog(self.preferences.offer_installation, existing=existing)
        self.dialog = dialog
        dialog.finished.connect(self._finish_dialog)
        dialog.install_button.clicked.connect(self.start_installation)
        dialog.cancellation_requested.connect(self._cancel.set)
        dialog.skip_offer.toggled.connect(self._save_dialog_preference)
        dialog.open()

    def _finish_dialog(self, _result: int) -> None:
        if self.dialog is not None:
            self.dialog.deleteLater()
            self.dialog = None

    def set_offer_on_startup(self, enabled: bool) -> bool:
        updated = InstallationPreferences(offer_installation=enabled)
        try:
            self.preferences_store.save(updated)
        except OSError:
            logger.exception("Unable to save installation preferences")
            QMessageBox.warning(
                self.dialog, "AutoPress", "Не удалось сохранить настройку установки.",
            )
            return False
        self.preferences = updated
        return True

    def _save_dialog_preference(self, skip: bool) -> None:
        if not self.set_offer_on_startup(not skip) and self.dialog is not None:
            checkbox = self.dialog.skip_offer
            previous = checkbox.blockSignals(True)
            checkbox.setChecked(not self.preferences.offer_installation)
            checkbox.blockSignals(previous)

    def start_installation(self) -> None:
        if self.dialog is None or self._operation is not None or self._closed:
            return
        self._cancel.clear()
        self.dialog.set_busy(True)
        self._operation = self._executor.submit(
            install_and_launch, self._cancel, self.dialog.options(),
        )
        self._timer.start()

    def poll(self) -> None:
        operation = self._operation
        if operation is None or not operation.done():
            return
        self._operation = None
        self._timer.stop()

        dialog = self.dialog
        if dialog is None:
            return
        dialog.set_busy(False)
        try:
            operation.result()
        except DownloadCancelled:
            dialog.status.setText("Установка отменена.")
        except URLError:
            logger.exception("Unable to contact GitHub during installation")
            dialog.status.setText("GitHub недоступен. Проверьте интернет и повторите попытку.")
        except Exception:
            logger.exception("Initial protected installation failed")
            dialog.status.setText(
                "Не удалось установить или открыть AutoPress. Подробности в журнале."
            )
        else:
            dialog.accept()
            QCoreApplication.quit()

    def uninstall(self) -> None:
        if not self.can_remove or self.active or self._closed:
            return
        self._removing = True
        try:
            answer = QMessageBox.question(
                None,
                "Удаление AutoPress",
                "Удалить установленный AutoPress? Макросы, настройки и журналы сохранятся.",
            )
            if answer == QMessageBox.StandardButton.Yes:
                request_removal()
                QCoreApplication.quit()
        except Exception:
            logger.exception("Unable to start uninstallation")
            QMessageBox.warning(
                None, "AutoPress", "Не удалось начать удаление. Подробности в журнале.",
            )
        finally:
            self._removing = False

    def cancel(self) -> None:
        if self.dialog is not None:
            self.dialog.reject()

    def close(self) -> None:
        self._closed = True
        self._cancel.set()
        self._timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
