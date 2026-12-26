import pytest

from src.backends import sendinput
from src.backends import winapi as api
from src.core.events import KeyboardEvent
from src.core.key_timer import KeyTimer, format_countdown


def test_timer_uses_absolute_deadline_and_fires_once():
    timer = KeyTimer()
    timer.start(2, 13, "editor", 10)
    assert timer.tick(11, None, own_window=True, safe=True) == (1, "running")
    assert timer.tick(12, "editor", own_window=False, safe=True) == (0, "ready")
    assert timer.tick(12.1, "editor", own_window=False, safe=True) == (0, "idle")
    assert format_countdown(360_002) == "100:00:02"


def test_timer_cancels_after_sleep_wrong_window_and_lock():
    for now, window, own, safe in [
        (7, "editor", False, True), (2, "browser", False, True),
        (2, "editor", False, False), (2, None, True, True),
    ]:
        timer = KeyTimer()
        timer.start(1, 13, "editor", 1)
        assert timer.tick(now, window, own_window=own, safe=safe) == (0, "cancelled")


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
