from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

from src.updates.github_client import GitHubClient
from src.updates.manager import (
    CHECK_INTERVAL,
    RETRY_INTERVAL,
    STARTUP_DELAY,
    UpdateManager,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make_manager(enabled=True):
    clock = FakeClock()
    client = Mock(spec=GitHubClient)
    client.check.return_value = None

    manager = UpdateManager(
        current_version="0.3.0",
        enabled=enabled,
        client=client,
        clock=clock,
    )

    return manager, clock, client


def wait_result(manager):
    deadline = monotonic() + 2

    while monotonic() < deadline:
        result = manager.poll(idle=True)

        if result is not None:
            return result

        sleep(0.005)

    raise AssertionError("Update check timeout")


def test_startup_delay():
    manager, clock, client = make_manager()

    assert not manager.request_check(idle=True)

    clock.advance(STARTUP_DELAY)

    assert manager.request_check(idle=True)
    assert wait_result(manager).error is None

    client.check.assert_called_once_with("0.3.0")


def test_busy_application():
    manager, clock, client = make_manager()
    clock.advance(STARTUP_DELAY)

    assert not manager.request_check(idle=False)

    client.check.assert_not_called()


def test_disabled_automatic_checks():
    manager, clock, client = make_manager(enabled=False)
    clock.advance(STARTUP_DELAY)

    assert not manager.request_check(idle=True)

    client.check.assert_not_called()


def test_manual_check_when_disabled():
    manager, _, client = make_manager(enabled=False)

    assert manager.request_check(idle=True, manual=True)
    assert wait_result(manager).manual

    client.check.assert_called_once()


def test_manual_check_while_busy():
    manager, _, client = make_manager()

    assert not manager.request_check(idle=False, manual=True)

    client.check.assert_not_called()


def test_check_interval():
    manager, clock, _ = make_manager()

    assert manager.request_check(idle=True, manual=True)
    wait_result(manager)

    clock.advance(CHECK_INTERVAL - 1)
    assert not manager.request_check(idle=True)

    clock.advance(1)
    assert manager.request_check(idle=True)

    wait_result(manager)


def test_network_error_retry():
    manager, clock, client = make_manager()
    client.check.side_effect = OSError("Network unavailable")

    assert manager.request_check(idle=True, manual=True)

    result = wait_result(manager)

    assert result.error == "Network unavailable"

    clock.advance(RETRY_INTERVAL - 1)
    assert not manager.request_check(idle=True)

    clock.advance(1)
    assert manager.request_check(idle=True)

    wait_result(manager)


def test_duplicate_check():
    manager, _, client = make_manager()
    gate = Event()

    def check(version):
        gate.wait(2)
        return None

    client.check.side_effect = check

    try:
        assert manager.request_check(idle=True, manual=True)
        assert not manager.request_check(idle=True, manual=True)
    finally:
        gate.set()

    wait_result(manager)


def test_deferred_result():
    manager, _, _ = make_manager()

    assert manager.request_check(idle=True, manual=True)

    deadline = monotonic() + 2

    while manager.busy and monotonic() < deadline:
        assert manager.poll(idle=False) is None
        sleep(0.005)

    assert not manager.busy
    assert manager.poll(idle=False) is None

    result = manager.poll(idle=True)

    assert result is not None
    assert result.manual


def test_enable_automatic_checks():
    manager, clock, _ = make_manager(enabled=False)

    manager.set_enabled(True)

    assert not manager.request_check(idle=True)

    clock.advance(STARTUP_DELAY)

    assert manager.request_check(idle=True)

    wait_result(manager)


def test_closed_manager():
    manager, clock, client = make_manager()

    manager.close()
    clock.advance(STARTUP_DELAY)

    assert not manager.request_check(idle=True)
    assert not manager.request_check(idle=True, manual=True)
    assert manager.poll(idle=True) is None

    client.check.assert_not_called()
