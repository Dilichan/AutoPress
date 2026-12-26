from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QScrollArea
from pytestqt.qtbot import QtBot

from src.backends.hardware_monitor import SYSTEM_DEVICE, NativeReading, read_native
from src.core.hardware_metrics import HardwareMetric as Metric
from src.core.hardware_metrics import HardwareReading
from src.storage.settings import OverlaySettings, SettingsStorage
from src.ui.hardware_metrics import BLUE, RED, YELLOW, header_metrics, metric_color
from src.ui.overlay import BASE_WIDTH, Overlay
from src.ui.settings_dialog import SettingsDialog


@pytest.mark.parametrize(
    ("metric", "value", "color"),
    [
        (Metric.CPU_LOAD, 0.0, BLUE),
        (Metric.GPU_LOAD, 49.9, BLUE),
        (Metric.MEMORY_LOAD, 50.0, YELLOW),
        (Metric.DISK_LOAD, 69.9, YELLOW),
        (Metric.CPU_LOAD, 70.0, RED),
        (Metric.BOARD_TEMPERATURE, 64.9, BLUE),
        (Metric.CPU_TEMPERATURE, 65.0, YELLOW),
        (Metric.GPU_TEMPERATURE, 80.0, YELLOW),
        (Metric.DISK_TEMPERATURE, 80.1, RED),
    ],
)
def test_fluxtop_header_thresholds(metric: Metric, value: float, color: str) -> None:
    assert metric_color(metric, value) == color


def test_unavailable_readings_and_order_in_header() -> None:
    readings = {
        Metric.CPU_LOAD: (HardwareReading(None, 0.0),),
        Metric.GPU_TEMPERATURE: (HardwareReading(0, None), HardwareReading(1, 82)),
    }
    header = header_metrics([Metric.GPU_TEMPERATURE, Metric.CPU_LOAD], readings)
    assert header.html.index("GPU&nbsp;0") < header.html.index("GPU&nbsp;1")
    assert header.html.index("GPU&nbsp;1") < header.html.index("ЦП")
    assert f'color:{RED};font-weight:600">82.0</span>' in header.html
    assert f'color:{BLUE};font-weight:600">0.0</span>' in header.html
    assert 'color:#9ca3af">—</span>' in header.html


def test_native_bridge_preserves_zero_and_unknown_values() -> None:
    def fill(_collector: int, _mask: int, output: Any, _length: int) -> int:
        output[0] = NativeReading(0, SYSTEM_DEVICE, 0)
        output[1] = NativeReading(3, 1, float("nan"))
        return 2

    native = Mock()
    native.autopress_hardware_read.side_effect = fill
    assert read_native(native, 1, 9) == {
        Metric.CPU_LOAD: (HardwareReading(None, 0.0),),
        Metric.GPU_TEMPERATURE: (HardwareReading(1, None),),
    }


def test_settings_persist_checkbox_click_order(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"schema_version":1,"fps_monitor_enabled":false}', encoding="utf-8")
    storage = SettingsStorage(path)
    settings = storage.load()
    assert not settings.hardware_metrics
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)
    assert not dialog.hardware_metrics.fps.isChecked()
    scroll = dialog.findChild(QScrollArea)
    assert scroll is not None
    content = scroll.widget()
    assert content is not None
    layout = content.layout()
    assert layout is not None
    first = layout.itemAt(0)
    assert first is not None
    assert first.widget() is dialog.hardware_metrics

    boxes = dialog.hardware_metrics._checkboxes
    boxes[Metric.DISK_TEMPERATURE].click()
    boxes[Metric.CPU_LOAD].click()
    boxes[Metric.GPU_LOAD].click()
    boxes[Metric.CPU_LOAD].click()
    boxes[Metric.CPU_LOAD].click()
    expected = [Metric.DISK_TEMPERATURE, Metric.GPU_LOAD, Metric.CPU_LOAD]
    new_settings = dialog.values(settings)
    storage.save(new_settings)
    assert storage.load().hardware_metrics == expected

    reopened = SettingsDialog(storage.load())
    qtbot.addWidget(reopened)
    assert reopened.hardware_metrics.selected == expected
    assert reopened.hardware_metrics._checkboxes[Metric.CPU_LOAD].text().startswith("3. ")


def test_overlay_uses_spare_header_width_then_expands(qtbot: QtBot) -> None:
    overlay = Overlay(OverlaySettings())
    qtbot.addWidget(overlay)
    overlay.set_fps("144 FPS")
    overlay.show()
    qtbot.waitUntil(lambda: overlay.fps_label.geometry().right() > BASE_WIDTH - 30)
    initial_fps_x = overlay.fps_label.x()

    overlay.set_hardware_metrics([Metric.CPU_LOAD], {Metric.CPU_LOAD: (HardwareReading(None, 23),)})
    qtbot.waitUntil(lambda: overlay.fps_label.x() < initial_fps_x)
    assert overlay.width() == BASE_WIDTH
    assert overlay.hardware_label.x() > overlay.fps_label.geometry().right()
    assert overlay.hardware_label.y() == overlay.fps_label.y()

    overlay.set_hardware_metrics(list(Metric), {})
    qtbot.waitUntil(lambda: overlay.width() > BASE_WIDTH)
    assert overlay.hardware_label.x() > overlay.fps_label.geometry().right()
    screen = overlay.target_screen()
    assert screen is not None
    assert overlay.geometry().right() <= screen.availableGeometry().right()

    overlay.set_hardware_metrics([], {})
    assert overlay.width() == BASE_WIDTH
    assert overlay.hardware_label.isHidden()
