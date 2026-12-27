from unittest.mock import Mock

import pytest

from src.backends import sendinput
from src.backends import winapi as api
from src.backends.desktop_context import Foreground
from src.core.events import KeyboardEvent
from src.core.key_timer import KeyTimer, format_countdown
from src.storage.settings import KeyTimerSettings
from src.ui import key_timer


def test_timer_uses_absolute_deadline_and_fires_once():
    timer = KeyTimer()
    timer.start(2, 13, 10)
    assert timer.tick(11, safe=True) == (1, "running")
    assert timer.tick(12, safe=True) == (0, "ready")
    assert timer.tick(12.1, safe=True) == (0, "idle")
    assert format_countdown(360_002) == "100:00:02"


def test_timer_cancels_after_sleep_or_lock():
    for now, safe in [(7, True), (2, False)]:
        timer = KeyTimer()
        timer.start(1, 13, 1)
        assert timer.tick(now, safe=safe) == (0, "cancelled")


@pytest.mark.parametrize("has_external_window", [True, False])
def test_timer_sends_one_key_without_checking_foreground(monkeypatch, has_external_window):
    desktop = Mock(current=Foreground(1, 10, 100), own_window=False)
    clock = Mock(side_effect=[11.0, 12.0])
    monkeypatch.setattr(key_timer, "monotonic", clock)
    monkeypatch.setattr(key_timer, "modifiers_pressed", lambda: False)
    monkeypatch.setattr(api.user32, "GetAsyncKeyState", lambda _: 0)
    controller = key_timer.KeyTimerController(
        KeyTimerSettings(), desktop, lambda: True, Mock(), Mock(),
    )
    backend = Mock()
    controller.backend = backend
    controller.model.start(2, 13, 10)
    desktop.current = None
    controller.tick()
    assert controller.model.active
    desktop.refresh.assert_not_called()
    desktop.current = Foreground(2, 20, 200) if has_external_window else None
    desktop.own_window = not has_external_window
    controller.tick()
    backend.tap_key.assert_called_once()
    desktop.refresh.assert_not_called()
    assert not controller.model.active


def test_timer_tap_batches_key_down_and_up(monkeypatch):
    calls = []

    def send(count, inputs, size):
        calls.append([inputs[i].data.keyboard.dwFlags for i in range(count)])
        return count

    monkeypatch.setattr(sendinput.api.user32, "SendInput", send)
    backend = sendinput.SendInputBackend()
    backend.tap_key(KeyboardEvent(time=0, vk=13, scan=0, pressed=True))
    assert calls == [[0, api.KEYEVENTF_KEYUP]]


def test_timer_partial_tap_only_retries_release(monkeypatch):
    calls = []

    def send(count, inputs, size):
        calls.append(count)
        return 1

    releases = []
    monkeypatch.setattr(sendinput.api.user32, "SendInput", send)
    monkeypatch.setattr(sendinput, "send_native",
                        lambda event: releases.append(event.data.keyboard.dwFlags))
    backend = sendinput.SendInputBackend()
    with pytest.raises(OSError):
        backend.tap_key(KeyboardEvent(time=0, vk=13, scan=0, pressed=True))
    backend.release_all()
    assert calls == [2]
    assert releases == [api.KEYEVENTF_KEYUP]
