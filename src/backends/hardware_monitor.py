import ctypes
import logging
from collections.abc import Iterable
from math import isfinite
from threading import Event, Lock, Thread
from time import monotonic

from src.backends.fps_monitor import native_monitor_path
from src.core.hardware_metrics import HardwareMetric, HardwareReading

logger = logging.getLogger("autopress.hardware")
METRICS = tuple(HardwareMetric)
METRIC_BITS = {metric: 1 << index for index, metric in enumerate(METRICS)}
EXTERNAL_SENSORS = frozenset({
    HardwareMetric.CPU_TEMPERATURE, HardwareMetric.MEMORY_TEMPERATURE,
    HardwareMetric.BOARD_TEMPERATURE,
})
MAX_READINGS = 256
SYSTEM_DEVICE = 0xFFFFFFFF


class NativeReading(ctypes.Structure):
    _fields_ = [
        ("metric", ctypes.c_uint32), ("device", ctypes.c_uint32), ("value", ctypes.c_double),
    ]


def read_native(
    library: ctypes.CDLL, collector: int, mask: int,
) -> dict[HardwareMetric, tuple[HardwareReading, ...]]:
    buffer = (NativeReading * MAX_READINGS)()
    count = library.autopress_hardware_read(collector, mask, buffer, len(buffer))
    readings: dict[HardwareMetric, list[HardwareReading]] = {}
    for item in buffer[:min(count, len(buffer))]:
        if item.metric >= len(METRICS):
            continue
        metric = METRICS[item.metric]
        value = item.value if isfinite(item.value) else None
        readings.setdefault(metric, []).append(
            HardwareReading(None if item.device == SYSTEM_DEVICE else item.device, value),
        )
    return {metric: tuple(items) for metric, items in readings.items()}


class HardwareSampler:
    def __init__(self, name: str, interval: float) -> None:
        self._name = name
        self._interval = interval
        self._lock = Lock()
        self._wake = Event()
        self._mask = 0
        self._generation = 0
        self._closed = False
        self._worker: Thread | None = None
        self._readings: dict[HardwareMetric, tuple[HardwareReading, ...]] = {}
        self._sampled_at = 0.0

    def configure(self, selected: Iterable[HardwareMetric], interval: float) -> None:
        mask = sum(METRIC_BITS[metric] for metric in set(selected))
        with self._lock:
            if self._closed or (mask == self._mask and interval == self._interval):
                return
            self._interval = interval
            self._mask = mask
            self._generation += 1
            self._readings = {
                metric: values for metric, values in self._readings.items()
                if METRIC_BITS[metric] & mask
            }
            if mask and self._worker is None:
                self._worker = Thread(target=self._run, name=self._name, daemon=True)
                self._worker.start()
            self._wake.set()

    def snapshot(self) -> dict[HardwareMetric, tuple[HardwareReading, ...]]:
        with self._lock:
            if monotonic() - self._sampled_at > 3 * self._interval:
                return {}
            return self._readings.copy()

    def _run(self) -> None:
        try:
            library = ctypes.CDLL(str(native_monitor_path()))
            library.autopress_hardware_create.restype = ctypes.c_void_p
            library.autopress_hardware_destroy.argtypes = [ctypes.c_void_p]
            library.autopress_hardware_destroy.restype = None
            library.autopress_hardware_read.argtypes = [
                ctypes.c_void_p, ctypes.c_uint32,
                ctypes.POINTER(NativeReading), ctypes.c_size_t,
            ]
            library.autopress_hardware_read.restype = ctypes.c_size_t
        except (OSError, AttributeError):
            logger.warning("Hardware metrics collector unavailable", exc_info=True)
            return

        collector = None
        try:
            while True:
                with self._lock:
                    if self._closed:
                        return
                    mask, generation, interval = self._mask, self._generation, self._interval
                    self._wake.clear()

                if mask:
                    collector = collector or library.autopress_hardware_create()
                    readings = read_native(library, collector, mask) if collector else {}
                    with self._lock:
                        if generation == self._generation:
                            self._readings = readings
                            self._sampled_at = monotonic()
                elif collector:
                    library.autopress_hardware_destroy(collector)
                    collector = None
                self._wake.wait(interval if mask else None)
        finally:
            if collector:
                library.autopress_hardware_destroy(collector)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._wake.set()
            worker = self._worker
        if worker is not None:
            worker.join(timeout=1)


class HardwareMonitor:
    def __init__(self) -> None:
        self._hardware = HardwareSampler("AutoPressHardware", 1.0)
        self._sensors = HardwareSampler("AutoPressSensors", 5.0)

    def configure(self, selected: Iterable[HardwareMetric], interval: float) -> None:
        metrics = set(selected)
        self._hardware.configure(metrics - EXTERNAL_SENSORS, interval)
        self._sensors.configure(metrics & EXTERNAL_SENSORS, max(5.0, interval))

    def snapshot(self) -> dict[HardwareMetric, tuple[HardwareReading, ...]]:
        return self._hardware.snapshot() | self._sensors.snapshot()

    def close(self) -> None:
        self._hardware.close()
        self._sensors.close()
