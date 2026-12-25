from threading import Event

import pytest

from src.backends import emergency
from src.backends.emergency import EmergencyMonitor


def test_emergency_cancel(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    cancelled = Event()
    notified = Event()

    monkeypatch.setattr(
        emergency.api.user32,
        "GetAsyncKeyState",
        lambda vk: 0x8000,
    )

    monitor = EmergencyMonitor(notified.set, cancelled.set)

    try:
        monitor.start()

        assert cancelled.wait(1)

        qtbot.waitUntil(notified.is_set, timeout=1000)
    finally:
        monitor.stop()


def test_emergency_monitor_stop(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    cancelled = Event()

    monkeypatch.setattr(
        emergency.api.user32,
        "GetAsyncKeyState",
        lambda vk: 0,
    )

    monitor = EmergencyMonitor(lambda: None, cancelled.set)

    monitor.start()
    monitor.stop()

    assert not cancelled.is_set()


def test_emergency_monitor_restart(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        emergency.api.user32,
        "GetAsyncKeyState",
        lambda vk: 0,
    )

    monitor = EmergencyMonitor(lambda: None, lambda: None)

    try:
        for _ in range(3):
            monitor.start()
            monitor.stop()
    finally:
        monitor.stop()
