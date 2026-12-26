from datetime import datetime
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter

from src.backends.desktop_context import DesktopContext
from src.backends.hook_worker import HookWorker
from src.core.activity import CLICK, FOCUS, KEYS, MOVE, SCROLL, ActivityRow, epoch_millis
from src.core.activity_replay import REPLAY_SPEED, DesktopPoint, HistoryEvent, prepare_activity_clip
from src.core.monitor_geometry import MonitorGeometry
from src.core.recorder import MacroRecorder
from src.core.screen_bounds import ScreenBounds
from src.storage.settings import AppSettings
from src.ui.activity_replay import ActivityOverlay, ActivityReplay, action_caption
from src.ui.activity_service import ActivityService
from src.ui.settings_dialog import SettingsDialog


def test_activity_replay_draws_at_desktop_coordinates_without_grabbing_focus(qtbot):
    monitor = MonitorGeometry("left", -1280, -120, 1280, 1024, scale=1.25)
    view = ActivityOverlay(monitor)
    qtbot.addWidget(view)
    view.resize(monitor.logical_width, monitor.logical_height)
    frames = prepare_activity_clip([HistoryEvent(100, MOVE, -1100, 50),
                                    HistoryEvent(200, CLICK, -1000, 50)]).frames
    view.set_frame(frames, 1, 0.5, (0.5,))
    assert view.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert view.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    image = QImage(view.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        view.render(painter, view.rect().topLeft())
    assert image.pixelColor(224, 136).alpha() > 0


def test_activity_coordinates_scale_only_on_the_matching_monitor():
    position = DesktopPoint(-960, 270, ScreenBounds(-1920, 0, 1920, 1080))
    assert position.on_screen(MonitorGeometry("left", -1920, 0, 2560, 1440, 2)) == (640, 180)
    assert position.on_screen(MonitorGeometry("right", 0, 0, 1920, 1080, 1)) is None


def test_activity_replay_compresses_duration_and_skips_idle_gaps():
    early, late = (HistoryEvent(100, MOVE), HistoryEvent(3_600_000, CLICK))
    sparse = prepare_activity_clip((early, late))
    assert sparse.seconds == pytest.approx(3.2)
    assert sparse.starts == pytest.approx((0.0, 0.8))
    assert [frame.recorded_ms for frame in sparse.frames] == [100, 3_600_000]
    busy = prepare_activity_clip(HistoryEvent(index * 1000, MOVE) for index in range(5000))
    assert len(busy.frames) == 5000
    assert busy.starts[-1] == pytest.approx(4999 / REPLAY_SPEED)
    assert busy.starts[10] == pytest.approx(10 / REPLAY_SPEED)
    assert busy.frames[-1].recorded_ms == 4_999_000


def test_action_batches_keep_fixed_speed_and_describe_recorded_buttons():
    clip = prepare_activity_clip([
        HistoryEvent(0, FOCUS, label="editor.exe"),
        HistoryEvent(100, CLICK, 10, 20, 1, "right"),
        HistoryEvent(200, CLICK, 30, 40, 1, "left"),
        HistoryEvent(230, CLICK, 30, 40, 1, "left"),
        HistoryEvent(300, SCROLL, 50, 60, -120, "horizontal"),
        HistoryEvent(400, KEYS, amount=3),
        HistoryEvent(600, FOCUS, label="terminal.exe"),
        HistoryEvent(700, CLICK, 50, 60, 1),
        HistoryEvent(800, FOCUS, label="idle.exe"),
    ])
    assert clip.starts == pytest.approx((0.0, 0.6 / REPLAY_SPEED))
    assert [frame.application for frame in clip.frames] == ["editor.exe", "terminal.exe"]
    assert action_caption(clip.frames[0]) == "ПКМ  ·  ЛКМ ×2  ·  Прокрутка ←  ·  Клавиатура ×3"
    assert action_caption(clip.frames[1]) == "Клик"
    assert [point.x for point, _ in clip.frames[0].clicks] == [10, 30, 30]


def test_history_button_requests_desktop_replay_and_keeps_privacy_settings(qtbot):
    settings = AppSettings()
    settings.activity.exclusions = ["private.exe"]
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)
    assert dialog.activity_replay.text() == "Визуализировать историю"
    earliest = dialog.history_start_ms()
    dialog.activity_timeline.setValue(90)
    assert dialog.history_start_ms() - earliest == 90 * 60_000
    assert "Начало просмотра" in dialog.activity_start_label.text()
    assert not dialog.activity_excluded.isVisible()
    dialog.activity_replay.click()
    assert dialog.visualize_history
    assert dialog.values(settings).activity.exclusions == ["private.exe"]


def test_desktop_replay_reads_without_starting_history_recording(qtbot, tmp_path, monkeypatch):
    hooks = HookWorker(MacroRecorder())
    history = ActivityService(tmp_path / "activity.sqlite3", hooks, DesktopContext())
    notify = Mock()
    replay = ActivityReplay(history, notify)
    try:
        replay.toggle()
        qtbot.waitUntil(lambda: not replay.active, timeout=3000)
        assert not hooks.is_running and not history.settings.enabled
        assert "нет записанных действий" in notify.call_args.args[1]

        now = epoch_millis(datetime.now())
        history.store.append([ActivityRow("", 0, CLICK, 50, 50, 1, recorded_ms=now)]).result(5)
        monkeypatch.setattr("src.ui.activity_replay.enumerate_monitors", lambda: [])
        replay.toggle()
        qtbot.waitUntil(lambda: replay._clip is not None, timeout=3000)
        assert replay.active and not hooks.is_running
        replay.toggle()
        assert not replay.active
    finally:
        replay.close()
        history.close()
