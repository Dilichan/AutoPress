import ctypes
from unittest.mock import patch

import pytest

from src.backends import winapi as api
from src.backends.hook_worker import HookWorker
from src.core.coordinate_normalizer import CoordinateNormalizer
from src.core.recorder import MacroRecorder
from src.core.screen_bounds import ScreenBounds


@pytest.mark.parametrize(
    ("message", "point", "expected", "event_type"),
    [
        (api.WM_MOUSEMOVE, (-100, 500), (0, 500), "mouse_move"),
        (api.WM_MOUSEMOVE, (3000, 1600), (2559, 1439), "mouse_move"),
        (api.WM_MOUSEMOVE, (100, 200), (100, 200), "mouse_move"),
        (api.WM_LBUTTONDOWN, (-20, 500), (0, 500), "mouse_button"),
        (api.WM_LBUTTONUP, (3000, 500), (2559, 500), "mouse_button"),
        (api.WM_MOUSEWHEEL, (100, -50), (100, 0), "mouse_wheel"),
        (api.WM_MOUSEHWHEEL, (100, 1500), (100, 1439), "mouse_wheel"),
    ],
)
def test_hook_recording_normalization(
    message, point, expected, event_type
):
    recorder = MacroRecorder()
    worker = HookWorker(recorder)
    worker._normalizer = CoordinateNormalizer([
        ScreenBounds(0, 0, 2560, 1440),
    ])

    data = api.MouseHookData()
    data.pt.x, data.pt.y = point
    data.mouseData = 120 << 16

    recorder.start()

    with patch.object(api.user32, "CallNextHookEx", return_value=0):
        worker._mouse_callback(
            api.HC_ACTION, message, ctypes.addressof(data)
        )

    macro = recorder.stop()

    assert worker.error is None
    assert len(macro.events) == 1

    event = macro.events[0].model_dump()

    assert event["type"] == event_type
    assert (event["x"], event["y"]) == expected


def test_injected_mouse_event_is_not_recorded():
    recorder = MacroRecorder()
    worker = HookWorker(recorder)
    worker._normalizer = CoordinateNormalizer([
        ScreenBounds(0, 0, 2560, 1440),
    ])

    data = api.MouseHookData()
    data.pt.x = -100
    data.pt.y = 500
    data.flags = api.LLMHF_INJECTED

    recorder.start()

    with patch.object(api.user32, "CallNextHookEx", return_value=0):
        worker._mouse_callback(
            api.HC_ACTION, api.WM_MOUSEMOVE, ctypes.addressof(data)
        )

    macro = recorder.stop()

    assert worker.error is None
    assert not macro.events


def test_negative_monitor_coordinates_preserved():
    recorder = MacroRecorder()
    worker = HookWorker(recorder)
    worker._normalizer = CoordinateNormalizer([
        ScreenBounds(0, 0, 2560, 1440),
        ScreenBounds(-1920, 0, 1920, 1080),
    ])

    data = api.MouseHookData()
    data.pt.x = -500
    data.pt.y = 300

    recorder.start()

    with patch.object(api.user32, "CallNextHookEx", return_value=0):
        worker._mouse_callback(
            api.HC_ACTION, api.WM_MOUSEMOVE, ctypes.addressof(data)
        )

    macro = recorder.stop()

    assert worker.error is None
    assert len(macro.events) == 1

    event = macro.events[0].model_dump()
    assert (event["x"], event["y"]) == (-500, 300)
