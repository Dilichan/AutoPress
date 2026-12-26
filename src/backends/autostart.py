import sys
from pathlib import Path
from typing import Any

import pywintypes
import win32api
import win32com.client
import win32con
import win32security

from src.updates.install_target import supports_self_update


class AutostartError(RuntimeError):
    pass


def current_user_sid() -> str:
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(),
        win32con.TOKEN_QUERY,
    )

    try:
        sid, _ = win32security.GetTokenInformation(
            token,
            win32security.TokenUser,
        )
        return win32security.ConvertSidToStringSid(sid)
    finally:
        win32api.CloseHandle(token)


class AutostartManager:
    def __init__(self, executable: Path | None = None) -> None:
        self.executable = executable if executable is not None else Path(sys.executable)
        self.sid = current_user_sid()
        self.task_name = f"AutoPress-Autostart-{self.sid}"

    def available(self) -> bool:
        return supports_self_update()

    def connect(self) -> tuple[Any, Any]:
        service = win32com.client.Dispatch("Schedule.Service")
        service.Connect()
        return service, service.GetFolder("\\")

    def find_task(self, folder: Any) -> Any:
        try:
            return folder.GetTask(self.task_name)
        except pywintypes.com_error as error:
            codes = {int(error.args[0]) & 0xFFFFFFFF}

            if len(error.args) > 2:
                details = error.args[2]

                if isinstance(details, tuple) and len(details) > 5:
                    if isinstance(details[5], int):
                        codes.add(details[5] & 0xFFFFFFFF)

            if 0x80070002 in codes:
                return None

            raise

    def _matches_account(self, identity: str | None) -> bool:
        if not identity:
            return False
        if identity == self.sid:
            return True

        try:
            sid, _, _ = win32security.LookupAccountName(None, identity)
            return win32security.ConvertSidToStringSid(sid) == self.sid
        except pywintypes.error:
            return False

    def matches(self, task: Any) -> bool:
        definition = task.Definition
        actions = definition.Actions
        triggers = definition.Triggers

        if actions.Count != 1 or triggers.Count != 1:
            return False

        action = actions.Item(1)
        trigger = triggers.Item(1)

        return (
            action.Type == 0
            and Path(action.Path) == self.executable
            and not action.Arguments
            and self._matches_account(definition.Principal.UserId)
            and definition.Principal.LogonType == 3
            and definition.Principal.RunLevel == 1
            and trigger.Type == 9
            and self._matches_account(trigger.UserId)
            and bool(trigger.Enabled)
        )

    def enabled(self) -> bool:
        _, folder = self.connect()
        task = self.find_task(folder)

        return (
            task is not None
            and bool(task.Enabled)
            and self.matches(task)
        )

    def enable(self) -> None:
        if not self.available():
            raise AutostartError("Protected installation required")

        service, folder = self.connect()
        existing = self.find_task(folder)

        if existing is not None:
            if not self.matches(existing):
                raise AutostartError("Conflicting autostart task")

            existing.Enabled = True
            return

        definition = service.NewTask(0)
        definition.RegistrationInfo.Description = "AutoPress user logon startup"

        definition.Principal.UserId = self.sid
        definition.Principal.LogonType = 3
        definition.Principal.RunLevel = 1

        trigger = definition.Triggers.Create(9)
        trigger.UserId = self.sid
        trigger.Enabled = True

        action = definition.Actions.Create(0)
        action.Path = str(self.executable)
        action.WorkingDirectory = str(self.executable.parent)

        settings = definition.Settings
        settings.Enabled = True
        settings.AllowDemandStart = True
        settings.DisallowStartIfOnBatteries = False
        settings.StopIfGoingOnBatteries = False
        settings.ExecutionTimeLimit = "PT0S"
        settings.MultipleInstances = 2

        folder.RegisterTaskDefinition(
            self.task_name,
            definition,
            2,
            self.sid,
            None,
            3,
        )

    def disable(self) -> None:
        _, folder = self.connect()
        task = self.find_task(folder)

        if task is None:
            return

        if not self.matches(task):
            raise AutostartError("Conflicting autostart task")

        folder.DeleteTask(self.task_name, 0)

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.enable()
        else:
            self.disable()


def remove_installation_tasks(executable: Path) -> None:
    manager = AutostartManager(executable)
    _, folder = manager.connect()
    prefix = "AutoPress-Autostart-"

    for task in folder.GetTasks(1):
        name = str(task.Name)
        if not name.startswith(prefix):
            continue
        sid = name.removeprefix(prefix)
        try:
            security_id = win32security.ConvertStringSidToSid(sid)
            canonical = win32security.ConvertSidToStringSid(security_id)
        except pywintypes.error:
            continue
        if canonical == sid:
            manager.sid = sid
            if manager.matches(task):
                folder.DeleteTask(name, 0)
