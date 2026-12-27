from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QGroupBox, QLabel, QVBoxLayout

from src.core.hardware_metrics import HardwareMetric as Metric
from src.core.hardware_metrics import HardwareReading
from src.ui.value_slider import ValueSlider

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
METRIC_WIDTH_SAMPLE = "100.0"
METRIC_NUMBER_STYLE = "font-family:Consolas,monospace;font-weight:600"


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
    components: dict[str, dict[Metric, dict[int | None, float | None]]] = {}
    for metric in selected:
        label = METRIC_LABELS[metric][1]
        components.setdefault(label, {})[metric] = {
            reading.device: reading.value for reading in readings.get(metric, ())
        }

    cells: list[str] = []
    widths: list[str] = []
    for label, metrics in components.items():
        devices: Sequence[int | None] = sorted({
            device for values in metrics.values() for device in values if device is not None
        })
        for device in devices or (None,):
            name = label if device is None else f"{label} {device}"
            cell = [escape(name).replace(" ", "&nbsp;")]
            width = [name]
            for metric, values in metrics.items():
                value = values.get(device)
                unit = "°C" if metric.is_temperature else "%"
                if value is None:
                    text, color = "—", "#9ca3af"
                else:
                    text, color = f"{value:.1f}", metric_color(metric, value)
                padded = text.rjust(len(METRIC_WIDTH_SAMPLE)).replace(" ", "&nbsp;")
                number = f'<span style="{METRIC_NUMBER_STYLE};color:{color}">{padded}</span>'
                cell.extend((number, unit))
                width.extend((METRIC_WIDTH_SAMPLE, unit))
            cells.append("&nbsp;".join(cell))
            widths.append(" ".join(width))
    return HeaderMetrics(" &nbsp;·&nbsp; ".join(cells), "  ·  ".join(widths))


class HardwareMetricsSettings(QGroupBox):
    changed = Signal()

    def __init__(self, selected: Sequence[Metric], fps_enabled: bool, interval: float) -> None:
        super().__init__("Показатели оверлея")
        self._selected: list[Metric] = []
        self._checkboxes: dict[Metric, QCheckBox] = {}
        layout = QVBoxLayout(self)
        self.fps = QCheckBox("Показывать FPS активного приложения")
        self.fps.setChecked(fps_enabled)
        self.fps.toggled.connect(lambda _checked: self.changed.emit())
        layout.addWidget(self.fps)
        hint = QLabel(
            "Отметьте нужные показатели. Компоненты появятся справа от FPS по порядку выбора."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        choices = QGridLayout()
        for index, metric in enumerate(Metric):
            checkbox = QCheckBox(METRIC_LABELS[metric][0])
            checkbox.toggled.connect(lambda checked, metric=metric: self._toggle(metric, checked))
            self._checkboxes[metric] = checkbox
            choices.addWidget(checkbox, index // 2, index % 2)
        layout.addLayout(choices)
        interval_label = QLabel("Интервал сбора показателей")
        self.interval = ValueSlider(1, 20, interval, " с", scale=2)
        interval_label.setBuddy(self.interval.slider)
        self.interval.slider.setAccessibleName(interval_label.text())
        self.interval.slider.setToolTip(
            "Датчики температуры ЦП, ОЗУ и платы опрашиваются не чаще раза в 5 с."
        )
        self.interval.slider.valueChanged.connect(lambda _value: self.changed.emit())
        layout.addWidget(interval_label)
        layout.addWidget(self.interval)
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
