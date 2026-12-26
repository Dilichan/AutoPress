from PySide6.QtGui import QImage, QPainter

from src.backends.desktop_context import DesktopContext
from src.backends.hook_worker import HookWorker
from src.core.activity import CLICK, MOVE, ActivityRow
from src.core.recorder import MacroRecorder
from src.ui.activity_replay import ActivityCanvas, ActivityReplay
from src.ui.activity_service import ActivityService


def test_activity_visualization_uses_two_monitor_coordinates_inside_own_canvas(qtbot):
    canvas = ActivityCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(620, 340)
    canvas.monitors = [[-1280, -120, 1280, 1024], [0, 0, 1920, 1080]]
    canvas.points = [ActivityRow("2026-12-26", 300, MOVE, -1000, 50),
                     ActivityRow("2026-12-26", 500, MOVE, 400, 200),
                     ActivityRow("2026-12-26", 600, CLICK, 400, 200)]
    canvas.position = 800
    image = QImage(canvas.size(), QImage.Format.Format_RGB32)
    with QPainter(image) as painter:
        canvas.render(painter, canvas.rect().topLeft())
    assert not image.isNull()
    assert image.pixelColor(350, 150) != image.pixelColor(0, 0)


def test_history_window_reads_without_activating_the_input_hook(qtbot, tmp_path):
    hooks = HookWorker(MacroRecorder())
    history = ActivityService(tmp_path / "activity.sqlite3", hooks, DesktopContext())
    try:
        dialog = ActivityReplay(history)
        qtbot.addWidget(dialog)
        qtbot.waitUntil(lambda: dialog._summary_job is None, timeout=3000)
        assert not hooks.is_running and not history.settings.enabled
        assert "Кликов: 0" in dialog.statistics.text()
        dialog.close()
    finally:
        history.close()
