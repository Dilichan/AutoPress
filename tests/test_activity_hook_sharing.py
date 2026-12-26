import ctypes
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from src.backends import winapi as api
from src.backends.desktop_context import Foreground
from src.backends.hook_worker import HookWorker
from src.backends.monitors import NativeMonitor
from src.core import activity
from src.core.activity import CLICK, KEYS, SCROLL, ActivityCapture
from src.core.recorder import MacroRecorder


def test_macro_and_activity_record_together_on_one_hook(monkeypatch):
    recorder = MacroRecorder()
    hooks = HookWorker(recorder)
    capture = ActivityCapture()
    thread = Mock()
    thread.is_alive.return_value = True

    def start_worker(*, wait: bool = True) -> None:
        hooks._thread = thread
        hooks._ready.set()

    start = Mock(side_effect=start_worker)
    monkeypatch.setattr(hooks, "_start_worker", start)
    monkeypatch.setattr(
        "src.backends.hook_worker.enumerate_monitors",
        lambda: [NativeMonitor("screen", 0, 0, 2560, 1440, True)],
    )
    monkeypatch.setattr("src.backends.hook_worker.win32gui.GetForegroundWindow", lambda: 42)
    monkeypatch.setattr(activity, "monotonic", lambda: 1.1)
    now = datetime(2026, 12, 26, 12, tzinfo=UTC)
    focus = Foreground(42, 100, 200, "editor.exe")
    capture.sample(focus, now, 1)
    hooks.set_activity(capture)

    recorder.start()
    hooks.start()
    key = api.KeyboardHookData()
    key.vkCode, key.scanCode = 65, 30
    mouse = api.MouseHookData()
    mouse.pt.x, mouse.pt.y = 120, 240
    with patch.object(api.user32, "CallNextHookEx", return_value=0):
        hooks._keyboard_callback(api.HC_ACTION, api.WM_KEYDOWN, ctypes.addressof(key))
        hooks._mouse_callback(api.HC_ACTION, api.WM_LBUTTONDOWN, ctypes.addressof(mouse))
        hooks.set_activity(None)
        assert hooks.is_running and not hooks._stop.is_set()
        hooks._keyboard_callback(api.HC_ACTION, api.WM_KEYUP, ctypes.addressof(key))
        hooks.set_activity(capture)
        hooks.stop_recording()
        hooks._keyboard_callback(api.HC_ACTION, api.WM_KEYDOWN, ctypes.addressof(key))
        hooks._mouse_callback(api.HC_ACTION, api.WM_RBUTTONDOWN, ctypes.addressof(mouse))
        mouse.mouseData = (-120 & 0xFFFF) << 16
        hooks._mouse_callback(api.HC_ACTION, api.WM_MOUSEHWHEEL, ctypes.addressof(mouse))

    macro = recorder.stop()
    assert [event.type for event in macro.events] == ["keyboard", "mouse_button", "keyboard"]
    rows = capture.sample(focus, now + timedelta(milliseconds=200), 1.2)
    observed = [(row.kind, row.amount, row.label) for row in rows
                if row.kind in (KEYS, CLICK, SCROLL)]
    assert observed == [
        (CLICK, 1, "left"), (CLICK, 1, "right"), (SCROLL, -120, "horizontal"), (KEYS, 2, ""),
    ]
    assert hooks.activity is capture and hooks.is_running
    start.assert_called_once_with(wait=False)


def test_history_callback_failure_does_not_stop_macro_recording(monkeypatch):
    recorder = MacroRecorder()
    hooks = HookWorker(recorder)
    capture = ActivityCapture()
    monkeypatch.setattr(capture, "input", Mock(side_effect=OSError("history unavailable")))
    monkeypatch.setattr("src.backends.hook_worker.win32gui.GetForegroundWindow", lambda: 42)
    hooks.activity = capture
    key = api.KeyboardHookData()
    key.vkCode, key.scanCode = 65, 30
    recorder.start()
    with patch.object(api.user32, "CallNextHookEx", return_value=0):
        hooks._keyboard_callback(api.HC_ACTION, api.WM_KEYDOWN, ctypes.addressof(key))
        hooks._keyboard_callback(api.HC_ACTION, api.WM_KEYUP, ctypes.addressof(key))
    assert isinstance(hooks.activity_error, OSError)
    assert hooks.error is None and not hooks._stop.is_set()
    assert len(recorder.stop().events) == 2
