from dataclasses import dataclass
from enum import StrEnum


class HardwareMetric(StrEnum):
    # Keep this order aligned with Metric in native/fps/hardware_metrics.cpp.
    CPU_LOAD = "cpu_load"
    CPU_TEMPERATURE = "cpu_temperature"
    GPU_LOAD = "gpu_load"
    GPU_TEMPERATURE = "gpu_temperature"
    MEMORY_LOAD = "memory_load"
    MEMORY_TEMPERATURE = "memory_temperature"
    DISK_LOAD = "disk_load"
    DISK_TEMPERATURE = "disk_temperature"
    BOARD_TEMPERATURE = "board_temperature"

    @property
    def is_temperature(self) -> bool:
        return self.value.endswith("_temperature")


@dataclass(frozen=True)
class HardwareReading:
    device: int | None
    value: float | None
