import ctypes
import math
import sys
from pathlib import Path
from threading import Event, Lock, Thread

from src.backends.desktop_context import Foreground


def fps_label(value: float) -> str:
    return f"{round(value)} FPS" if math.isfinite(value) and value >= 1 else "— FPS"


def native_monitor_path() -> Path:
    project = Path(__file__).resolve().parents[2]
    bundle = getattr(sys, "_MEIPASS", None)
    directory = Path(bundle) if bundle else project / "build" / "fps"
    return directory / "autopress_fps.dll"


class FpsMonitor:
    def __init__(self) -> None:
        self._path = native_monitor_path()
        self._guard = Lock()
        self._wake = Event()
        self._target: Foreground | None = None
        self._epoch = 0
        self._value = -1.0
        self._enabled = self._closing = False
        self._worker: Thread | None = None

    def configure(self, enabled: bool, target: Foreground | None) -> None:
        with self._guard:
            if self._closing or (enabled, target) == (self._enabled, self._target):
                return
            self._enabled, self._target = enabled, target
            self._epoch += 1
            self._value = -1.0
            if enabled and self._worker is None:
                self._worker = Thread(target=self._run, name="AutoPressFPS", daemon=True)
                self._worker.start()
            self._wake.set()

    @property
    def label(self) -> str:
        with self._guard:
            return fps_label(self._value) if self._enabled else ""

    def _run(self) -> None:
        try:
            lib = ctypes.CDLL(str(self._path))
        except OSError:
            return
        lib.autopress_fps_create.restype = ctypes.c_void_p
        lib.autopress_fps_destroy.argtypes = [ctypes.c_void_p]
        lib.autopress_fps_destroy.restype = None
        lib.autopress_fps_read.argtypes = [
            ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint64,
        ]
        lib.autopress_fps_read.restype = ctypes.c_double
        collector = None
        try:
            while True:
                with self._guard:
                    if self._closing:
                        break
                    enabled, target, epoch = self._enabled, self._target, self._epoch
                    self._wake.clear()
                if enabled:
                    collector = collector or lib.autopress_fps_create()
                    value = lib.autopress_fps_read(
                        collector, target.window if target else 0,
                        target.pid if target else 0, epoch,
                    )
                    with self._guard:
                        if epoch == self._epoch:
                            self._value = value
                elif collector:
                    lib.autopress_fps_destroy(collector)
                    collector = None
                self._wake.wait(0.5 if enabled else None)
        finally:
            if collector:
                lib.autopress_fps_destroy(collector)

    def close(self) -> None:
        with self._guard:
            self._closing = True
            self._wake.set()
        if self._worker is not None:
            self._worker.join(timeout=5)
