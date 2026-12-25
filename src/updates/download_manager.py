import logging
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock, Thread

from src.updates.downloader import DownloadCancelled
from src.updates.lifecycle import discard_update
from src.updates.models import ReleaseInfo
from src.updates.secure_downloader import download_secure_update

logger = logging.getLogger("autopress.updates")


@dataclass(frozen=True, slots=True)
class DownloadResult:
    path: Path | None = None
    error: str | None = None
    cancelled: bool = False


@dataclass(frozen=True, slots=True)
class DownloadProgress:
    received: int = 0
    total: int = 0


class DownloadManager:
    def __init__(
        self,
        current_version: str,
        directory: Path,
    ) -> None:
        self.current_version = current_version
        self.directory = directory

        self._worker: Thread | None = None
        self._cancel = Event()
        self._lock = Lock()
        self._progress = DownloadProgress()
        self._results: Queue[DownloadResult] = Queue()
        self._closed = False

    @property
    def busy(self) -> bool:
        return self._worker is not None

    @property
    def progress(self) -> DownloadProgress:
        with self._lock:
            return self._progress

    def _set_progress(self, received: int, total: int) -> None:
        with self._lock:
            self._progress = DownloadProgress(received, total)

    def start(self, release: ReleaseInfo) -> bool:
        if self._closed or self.busy:
            return False

        self._cancel = Event()
        self._set_progress(0, 0)

        def run() -> None:
            try:
                path = download_secure_update(
                    release,
                    self.current_version,
                    self._cancel,
                    self._set_progress,
                )

                if self._cancel.is_set():
                    discard_update(path.name)
                    result = DownloadResult(cancelled=True)
                else:
                    result = DownloadResult(path=path)

            except DownloadCancelled:
                logger.info("Update download cancelled")
                result = DownloadResult(cancelled=True)

            except Exception as error:
                logger.error(
                    "Update download failed: %s",
                    type(error).__name__,
                )

                result = DownloadResult(
                    error=type(error).__name__,
                )

            self._results.put(result)

        self._worker = Thread(
            target=run,
            name="UpdateDownload",
            daemon=True,
        )

        try:
            self._worker.start()
        except Exception:
            self._worker = None
            raise

        return True

    def poll(self) -> DownloadResult | None:
        if self._worker is None or self._worker.is_alive():
            return None

        self._worker.join()
        self._worker = None

        try:
            return self._results.get_nowait()
        except Empty:
            return DownloadResult(error="Missing download result")

    def cancel(self) -> None:
        self._cancel.set()

    def close(self) -> None:
        self._closed = True
        self.cancel()

        worker = self._worker

        if worker is None:
            return

        worker.join(timeout=3.0)

        if worker.is_alive():
            logger.warning("Update worker shutdown timeout")
            return

        result = self.poll()

        if result is not None and result.path is not None:
            try:
                discard_update(result.path.name)
            except Exception:
                logger.exception("Unable to discard update during shutdown")
