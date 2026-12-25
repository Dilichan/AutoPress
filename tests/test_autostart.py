from unittest.mock import Mock

import pytest
import pywintypes

from src.backends.autostart import AutostartError, AutostartManager


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setattr(
        "src.backends.autostart.current_user_sid",
        lambda: "S-1-5-21-1000",
    )
    return AutostartManager()


@pytest.mark.parametrize(
    "arguments",
    [
        (-2147024894, "Not found", None, None),
        (
            -2147352567,
            "COM error",
            (0, None, None, None, 0, -2147024894),
            None,
        ),
    ],
)
def test_missing_task(manager, arguments):
    folder = Mock()
    folder.GetTask.side_effect = pywintypes.com_error(*arguments)

    assert manager.find_task(folder) is None


def test_access_denied_is_not_hidden(manager):
    folder = Mock()
    folder.GetTask.side_effect = pywintypes.com_error(
        -2147024891,
        "Access denied",
        None,
        None,
    )

    with pytest.raises(pywintypes.com_error):
        manager.find_task(folder)


def test_missing_task_is_disabled(manager, monkeypatch):
    folder = Mock()
    monkeypatch.setattr(manager, "connect", lambda: (Mock(), folder))
    monkeypatch.setattr(manager, "find_task", lambda folder: None)

    assert not manager.enabled()


def test_unsafe_installation_cannot_enable(manager, monkeypatch):
    connect = Mock()

    monkeypatch.setattr(manager, "available", lambda: False)
    monkeypatch.setattr(manager, "connect", connect)

    with pytest.raises(AutostartError):
        manager.enable()

    connect.assert_not_called()


def test_conflicting_task_cannot_be_deleted(manager, monkeypatch):
    folder = Mock()
    task = Mock()

    monkeypatch.setattr(manager, "connect", lambda: (Mock(), folder))
    monkeypatch.setattr(manager, "find_task", lambda folder: task)
    monkeypatch.setattr(manager, "matches", lambda task: False)

    with pytest.raises(AutostartError):
        manager.disable()

    folder.DeleteTask.assert_not_called()


def test_disable_missing_task(manager, monkeypatch):
    folder = Mock()

    monkeypatch.setattr(manager, "connect", lambda: (Mock(), folder))
    monkeypatch.setattr(manager, "find_task", lambda folder: None)

    manager.disable()

    folder.DeleteTask.assert_not_called()
