from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QEasingCurve, QRect
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QScrollArea
from pytestqt.qtbot import QtBot

from src.backends.hardware_monitor import SYSTEM_DEVICE, NativeReading, read_native
from src.core.hardware_metrics import HardwareMetric as Metric
from src.core.hardware_metrics import HardwareReading
from src.core.state import AppState
from src.storage.settings import OverlaySettings, SettingsStorage
from src.ui.hardware_metrics import BLUE, RED, YELLOW, header_metrics, metric_color
from src.ui.overlay import HORIZONTAL_PADDING, Overlay, panel_radii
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
    assert f'color:{RED}">&nbsp;82.0</span>' in header.html
    assert f'color:{BLUE}">&nbsp;&nbsp;0.0</span>' in header.html
    assert 'color:#9ca3af">&nbsp;&nbsp;&nbsp;&nbsp;—</span>' in header.html


def test_load_and_temperature_share_one_label_per_device() -> None:
    readings = {
        Metric.CPU_LOAD: (HardwareReading(None, 25),),
        Metric.CPU_TEMPERATURE: (HardwareReading(None, 61),),
        Metric.GPU_LOAD: (HardwareReading(0, 76), HardwareReading(1, 42)),
        Metric.GPU_TEMPERATURE: (HardwareReading(1, 67),),
        Metric.DISK_LOAD: (HardwareReading(2, 15),),
    }
    selected = [
        Metric.CPU_TEMPERATURE, Metric.GPU_LOAD, Metric.CPU_LOAD,
        Metric.DISK_LOAD, Metric.GPU_TEMPERATURE, Metric.DISK_TEMPERATURE,
    ]
    header = header_metrics(selected, readings)
    cpu, gpu_0, gpu_1, disk = header.html.split(" &nbsp;·&nbsp; ")
    assert cpu.count("ЦП") == 1 and cpu.index("61.0") < cpu.index("25.0")
    assert gpu_0.count("GPU&nbsp;0") == 1 and "76.0" in gpu_0 and "—" in gpu_0
    assert gpu_1.count("GPU&nbsp;1") == 1 and gpu_1.index("42.0") < gpu_1.index("67.0")
    assert disk.count("Диск&nbsp;2") == 1 and "15.0" in disk and "—" in disk
    assert header.width_sample == (
        "ЦП 100.0 °C 100.0 %  ·  GPU 0 100.0 % 100.0 °C  ·  "
        "GPU 1 100.0 % 100.0 °C  ·  Диск 2 100.0 % 100.0 °C"
    )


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
    assert dialog.hardware_metrics.interval.value() == 1
    dialog.hardware_metrics.interval.slider.setValue(1)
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
    assert reopened.hardware_metrics.interval.value() == 0.5
    assert reopened.hardware_metrics._checkboxes[Metric.CPU_LOAD].text().startswith("3. ")


def test_overlay_header_keeps_uniform_gaps_with_four_digit_fps(qtbot: QtBot) -> None:
    overlay = Overlay(OverlaySettings())
    qtbot.addWidget(overlay)
    overlay.set_fps("5 FPS")
    overlay.show()
    gap = overlay._header.spacing()
    fps_x = overlay.brand.geometry().right() + 1 + gap
    qtbot.waitUntil(lambda: overlay.fps_label.x() == fps_x)
    assert overlay.brand.width() == overlay.brand.sizeHint().width()
    fps_width = overlay.fps_label.width()
    assert fps_width >= overlay.fps_label.sizeHint().width()
    compact_width = overlay.width()

    overlay.set_hardware_metrics([Metric.CPU_LOAD], {Metric.CPU_LOAD: (HardwareReading(None, 23),)})
    qtbot.waitUntil(
        lambda: overlay.hardware_label.x() == overlay.fps_label.geometry().right() + 1 + gap,
    )
    assert overlay.width() > compact_width
    assert overlay.fps_label.x() == fps_x
    assert overlay.hardware_label.y() == overlay.fps_label.y()

    overlay.set_hardware_metrics(list(Metric), {})
    assert overlay.width() > compact_width
    expanded_width = overlay.width()
    metrics_x = overlay.hardware_label.x()
    overlay.set_fps("9999 FPS")
    assert overlay.fps_label.width() == fps_width
    assert overlay.fps_label.width() >= overlay.fps_label.sizeHint().width()
    assert overlay.fps_label.x() == fps_x
    assert overlay.hardware_label.x() == metrics_x
    assert overlay.hardware_label.x() == overlay.fps_label.geometry().right() + 1 + gap
    assert overlay.width() == expanded_width
    screen = overlay.target_screen()
    assert screen is not None
    assert overlay.geometry().right() <= screen.availableGeometry().right()

    overlay.set_fps("")
    qtbot.waitUntil(lambda: overlay.hardware_label.x() == fps_x)
    assert overlay.fps_label.isHidden()

    overlay.set_hardware_metrics([], {})
    assert overlay.width() <= compact_width
    assert overlay.hardware_label.isHidden()


def test_live_metric_text_keeps_units_and_next_component_in_place(qtbot: QtBot) -> None:
    overlay = Overlay(OverlaySettings())
    qtbot.addWidget(overlay)
    selected = [Metric.CPU_LOAD, Metric.CPU_TEMPERATURE, Metric.GPU_LOAD]
    positions = set()
    for load, temp in ((0, None), (9.9, 65), (99.9, -10), (100, 125)):
        overlay.set_hardware_metrics(selected, {
            Metric.CPU_LOAD: (HardwareReading(None, load),),
            Metric.CPU_TEMPERATURE: (HardwareReading(None, temp),),
            Metric.GPU_LOAD: (HardwareReading(0, 100 - load),),
        })
        text = QTextDocument()
        text.setDefaultFont(overlay.hardware_label.font())
        text.setDocumentMargin(0)
        text.setHtml(overlay.hardware_label.text())
        text.setTextWidth(overlay.hardware_label.width())
        text.size()
        block = text.begin()
        layout = block.layout()
        assert layout is not None
        assert layout.lineCount() == 1
        line = layout.lineAt(0)
        positions.add(tuple(
            cast("tuple[float, int]", line.cursorToX(block.text().index(part)))[0]
            for part in ("%", "°C", "GPU")
        ))

    assert len(positions) == 1


def test_overlay_shows_selected_macro_with_expanded_hints(qtbot: QtBot) -> None:
    overlay = Overlay(OverlaySettings())
    qtbot.addWidget(overlay)
    overlay.set_selected_macro("macro-name")
    assert overlay.selected_label.isHidden()
    overlay.toggle_hints()
    assert not overlay.selected_label.isHidden()
    assert overlay.selected_label.text() == "macro-name"
    overlay.toggle_hints()
    assert overlay.selected_label.isHidden()

    overlay.set_state(AppState.PLAYING)
    assert not overlay.selected_label.isHidden()
    assert overlay.selected_label.text() == "macro-name"
    overlay.set_state(AppState.IDLE)
    assert overlay.selected_label.isHidden()
    overlay.toggle_hints()
    overlay.set_selected_macro(None)
    assert overlay.selected_label.isHidden()


def test_panel_corners_follow_monitor_edges() -> None:
    area = QRect(-1920, 0, 1920, 1080)
    assert panel_radii(QRect(-1800, 50, 320, 60), area) == (10, 10, 10, 10)
    assert panel_radii(QRect(-1920, 50, 320, 60), area) == (0, 10, 10, 0)
    assert panel_radii(QRect(-320, 1020, 320, 60), area) == (10, 0, 0, 0)


def test_overlay_resizes_below_expanded_content_height(qtbot: QtBot) -> None:
    overlay = Overlay(OverlaySettings(hints_visible=True))
    qtbot.addWidget(overlay)
    overlay.set_selected_macro("macro-name")
    compact_height = overlay.height() // 2
    overlay._set_panel_height(compact_height)

    assert overlay.height() == compact_height
    assert overlay.panel.geometry() == overlay.rect()


def test_expanded_hints_use_two_blocks_in_requested_order(qtbot: QtBot) -> None:
    overlay = Overlay(OverlaySettings(hints_visible=True))
    qtbot.addWidget(overlay)
    assert overlay.details.font().pixelSize() == 13
    assert overlay.secondary_hints.font().pixelSize() == 11
    assert [line.split("  ", 1)[0] for line in overlay.details.text().splitlines()] == [
        "Ctrl+X", "Ctrl+B", "Ctrl+N", "Ctrl+Alt+T", "Ctrl+Alt+V",
    ]
    assert [line.split("  ", 1)[0] for line in overlay.secondary_hints.text().splitlines()] == [
        "Ctrl+M", "Ctrl+Alt+O", "Ctrl+Alt+Space", "Ctrl+Alt+H",
        "F12", "Ctrl+Alt+Esc", "Ctrl+Alt+Q", "Ctrl+H",
    ]


def test_overlay_animates_height_with_bottom_edge_attached(qtbot: QtBot) -> None:
    overlay = Overlay(OverlaySettings())
    qtbot.addWidget(overlay)
    screen = overlay.target_screen()
    assert screen is not None
    bottom = screen.availableGeometry().bottom()
    overlay.settings.y = bottom
    overlay.restore_position()
    qtbot.wait(200)
    initial = overlay.height()
    compact_width = overlay.width()
    assert overlay._height_transition.easingCurve().type() == QEasingCurve.Type.OutExpo
    overlay.toggle_hints()
    longest_line = max(
        overlay.details.fontMetrics().horizontalAdvance(line)
        for line in overlay.details.text().splitlines()
    )
    assert overlay.width() == longest_line + 2 * HORIZONTAL_PADDING
    assert overlay.width() > compact_width
    target = overlay._target_height
    qtbot.waitUntil(
        lambda: initial < overlay.height() < target and overlay.geometry().bottom() == bottom
    )
    qtbot.waitUntil(lambda: overlay.height() == target and overlay.geometry().bottom() == bottom)
    overlay.toggle_hints()
    assert overlay.width() == compact_width
    qtbot.waitUntil(lambda: initial < overlay.height() < target)
    qtbot.waitUntil(
        lambda: abs(overlay.height() - initial) <= 1 and overlay.geometry().bottom() == bottom
    )
