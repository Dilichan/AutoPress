import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile


def application_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    return Path(__file__).resolve().parents[2]


def configure_logging(root: Path) -> logging.Logger:
    directory = root / "logs"
    directory.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("macro_recorder")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s"
    )

    handler = RotatingFileHandler(
        directory / "application.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    if sys.stderr is not None:
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(formatter)
        logger.addHandler(console)

    return logger


class SingleInstance:
    def __init__(self, root: Path) -> None:
        self._lock = QLockFile(str(root / "application.lock"))
        self._lock.setStaleLockTime(0)

    def acquire(self) -> bool:
        return self._lock.tryLock(0)

    def release(self) -> None:
        self._lock.unlock()


def configure_process_priority() -> None:
    import win32api
    import win32process

    win32process.SetPriorityClass(
        win32api.GetCurrentProcess(),
        win32process.ABOVE_NORMAL_PRIORITY_CLASS,
    )
