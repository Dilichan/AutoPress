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


@pytest.mark.parametrize(
    ("principal", "trigger_user", "expected"),
    [
        ("S-1-5-21-1000", "S-1-5-21-1000", True),
        ("User", "DESKTOP\\User", True),
        ("Other", "DESKTOP\\User", False),
        ("User", "Other", False),
        ("User", "Unknown", False),
    ],
)
def test_task_matches_account_names_returned_by_scheduler(
    manager, monkeypatch, principal, trigger_user, expected,
):
    def account_sid(system, name):
        accounts = {"User": manager.sid, "DESKTOP\\User": manager.sid, "Other": "S-1-5-21-1001"}
        if name not in accounts:
            raise pywintypes.error(1332, "LookupAccountName", "Account not found")
        return accounts[name], "DESKTOP", 1

    monkeypatch.setattr("src.backends.autostart.win32security.LookupAccountName", account_sid)
    monkeypatch.setattr("src.backends.autostart.win32security.ConvertSidToStringSid", str)

    task = Mock()
    definition = task.Definition
    definition.Actions.Count = definition.Triggers.Count = 1
    definition.Actions.Item.return_value = Mock(Type=0, Path=str(manager.executable), Arguments="")
    definition.Principal.UserId = principal
    definition.Principal.LogonType = 3
    definition.Principal.RunLevel = 1
    definition.Triggers.Item.return_value = Mock(Type=9, UserId=trigger_user, Enabled=True)

    assert manager.matches(task) is expected
