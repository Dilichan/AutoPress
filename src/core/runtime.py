import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile


def application_root() -> Path:
    directory = Path(os.environ["LOCALAPPDATA"]) / "AutoPress"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def configure_logging(root: Path) -> logging.Logger:
    directory = root / "logs"
    directory.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("autopress")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    handler = RotatingFileHandler(
        directory / "application.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    for filename, level in (
        ("errors.log", logging.ERROR),
        ("crash.log", logging.CRITICAL),
    ):
        error_handler = RotatingFileHandler(
            directory / filename,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        error_handler.setLevel(level)
        error_handler.setFormatter(formatter)
        logger.addHandler(error_handler)

    if sys.stderr is not None:
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(formatter)
        logger.addHandler(console)

    return logger


def install_exception_handlers(logger: logging.Logger) -> None:
    def handle_exception(exc_type, exc_value, traceback) -> None:
        logger.critical(
            "Unhandled exception",
            exc_info=(exc_type, exc_value, traceback),
        )

    def handle_thread_exception(args: threading.ExceptHookArgs) -> None:
        logger.critical(
            "Unhandled thread exception",
            exc_info=args.exc_value,
        )

    sys.excepthook = handle_exception
    threading.excepthook = handle_thread_exception


class SingleInstance:
    def __init__(self, root: Path) -> None:
        self._lock = QLockFile(str(root / "application.lock"))
        self._lock.setStaleLockTime(0)

    def acquire(self, timeout_ms: int = 0) -> bool:
        return self._lock.tryLock(timeout_ms)

    def occupied(self) -> bool:
        return self._lock.error() == QLockFile.LockError.LockFailedError

    def release(self) -> None:
        self._lock.unlock()


def configure_process_priority() -> None:
    import win32api
    import win32process

    win32process.SetPriorityClass(
        win32api.GetCurrentProcess(),
        win32process.ABOVE_NORMAL_PRIORITY_CLASS,
    )


def install_native_diagnostics(root: Path, logger: logging.Logger) -> None:
    import atexit
    import faulthandler

    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    crash_file = (root / "logs" / "native_crash.log").open("a", encoding="utf-8")
    faulthandler.enable(file=crash_file, all_threads=True)

    def cleanup() -> None:
        qInstallMessageHandler(None)
        faulthandler.disable()
        crash_file.close()

    atexit.register(cleanup)

    def qt_handler(mode, context, message) -> None:
        levels = {
            QtMsgType.QtDebugMsg: logging.DEBUG,
            QtMsgType.QtInfoMsg: logging.INFO,
            QtMsgType.QtWarningMsg: logging.WARNING,
            QtMsgType.QtCriticalMsg: logging.ERROR,
            QtMsgType.QtFatalMsg: logging.CRITICAL,
        }
        logger.log(levels.get(mode, logging.WARNING), "Qt: %s", message)

    qInstallMessageHandler(qt_handler)
