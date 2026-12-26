from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QGroupBox, QLabel, QVBoxLayout

from src.core.hardware_metrics import HardwareMetric as Metric
from src.core.hardware_metrics import HardwareReading

METRIC_LABELS = {
    Metric.CPU_LOAD: ("ЦП · загрузка", "ЦП"),
    Metric.CPU_TEMPERATURE: ("ЦП · температура", "ЦП"),
    Metric.GPU_LOAD: ("GPU · загрузка", "GPU"),
    Metric.GPU_TEMPERATURE: ("GPU · температура", "GPU"),
    Metric.MEMORY_LOAD: ("ОЗУ · использование", "ОЗУ"),
    Metric.MEMORY_TEMPERATURE: ("ОЗУ · температура", "ОЗУ"),
    Metric.DISK_LOAD: ("Диски · активность", "Диск"),
    Metric.DISK_TEMPERATURE: ("Диски · температура", "Диск"),
    Metric.BOARD_TEMPERATURE: ("Системная плата · температура", "Плата"),
}
BLUE = "#60a5fa"
YELLOW = "#facc15"
RED = "#f87171"


def metric_color(metric: Metric, value: float) -> str:
    if metric.is_temperature:
        return BLUE if value < 65 else YELLOW if value <= 80 else RED
    return BLUE if value < 50 else YELLOW if value < 70 else RED


@dataclass(frozen=True)
class HeaderMetrics:
    html: str
    width_sample: str


def header_metrics(
    selected: Sequence[Metric], readings: Mapping[Metric, tuple[HardwareReading, ...]],
) -> HeaderMetrics:
    cells: list[str] = []
    widths: list[str] = []
    for metric in selected:
        unit = "°C" if metric.is_temperature else "%"
        widest = "125.0" if metric.is_temperature else "100.0"
        for reading in readings.get(metric) or (HardwareReading(None, None),):
            label = METRIC_LABELS[metric][1]
            if reading.device is not None:
                label += f" {reading.device}"
            name = escape(label).replace(" ", "&nbsp;")
            if reading.value is None:
                number = '<span style="color:#9ca3af">—</span>'
            else:
                color = metric_color(metric, reading.value)
                number = f'<span style="color:{color};font-weight:600">{reading.value:.1f}</span>'
            cells.append(f"{name}&nbsp;{number}&nbsp;{unit}")
            widths.append(f"{label} {widest} {unit}")
    return HeaderMetrics(" &nbsp;·&nbsp; ".join(cells), "  ·  ".join(widths))


class HardwareMetricsSettings(QGroupBox):
    changed = Signal()

    def __init__(self, selected: Sequence[Metric], fps_enabled: bool) -> None:
        super().__init__("Показатели оверлея")
        self._selected: list[Metric] = []
        self._checkboxes: dict[Metric, QCheckBox] = {}
        layout = QVBoxLayout(self)
        self.fps = QCheckBox("Показывать FPS активного приложения")
        self.fps.setChecked(fps_enabled)
        self.fps.toggled.connect(lambda _checked: self.changed.emit())
        layout.addWidget(self.fps)
        hint = QLabel("Отметьте нужные показатели. Они появятся справа от FPS в порядке включения.")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        choices = QGridLayout()
        for index, metric in enumerate(Metric):
            checkbox = QCheckBox(METRIC_LABELS[metric][0])
            checkbox.toggled.connect(lambda checked, metric=metric: self._toggle(metric, checked))
            self._checkboxes[metric] = checkbox
            choices.addWidget(checkbox, index // 2, index % 2)
        layout.addLayout(choices)
        self.set_selection(selected)

    @property
    def selected(self) -> list[Metric]:
        return self._selected.copy()

    def set_selection(self, selected: Sequence[Metric]) -> None:
        self._selected = list(dict.fromkeys(selected))
        for metric, checkbox in self._checkboxes.items():
            with QSignalBlocker(checkbox):
                checkbox.setChecked(metric in self._selected)
        self._show_order()

    def _toggle(self, metric: Metric, checked: bool) -> None:
        if checked:
            self._selected.append(metric)
        else:
            self._selected.remove(metric)
        self._show_order()
        self.changed.emit()

    def _show_order(self) -> None:
        order = {metric: index for index, metric in enumerate(self._selected, start=1)}
        for metric, checkbox in self._checkboxes.items():
            label = METRIC_LABELS[metric][0]
            position = order.get(metric)
            checkbox.setText(f"{position}. {label}" if position is not None else label)
