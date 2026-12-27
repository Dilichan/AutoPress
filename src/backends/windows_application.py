import winreg
from pathlib import Path
from subprocess import list2cmdline

from src.version import APP_NAME, APP_VERSION

WINDOWS_UNINSTALL = "--uninstall"
APP_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\AutoPress"
REGISTRY_VIEW = winreg.KEY_WOW64_64KEY


def uninstall_command(target: Path) -> str:
    return list2cmdline([str(target), WINDOWS_UNINSTALL])


def owned_registration(key: winreg.HKEYType, target: Path) -> bool:
    try:
        location, _ = winreg.QueryValueEx(key, "InstallLocation")
        command, _ = winreg.QueryValueEx(key, "UninstallString")
    except FileNotFoundError:
        return False
    return (
        isinstance(location, str)
        and Path(location) == target.parent
        and command == uninstall_command(target)
    )


def register_windows_application(target: Path) -> None:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, APP_KEY, 0, winreg.KEY_READ | REGISTRY_VIEW,
        ) as existing:
            if not owned_registration(existing, target):
                raise OSError("Conflicting Windows installation entry")
    except FileNotFoundError:
        pass

    with winreg.CreateKeyEx(
        winreg.HKEY_LOCAL_MACHINE, APP_KEY, 0, winreg.KEY_SET_VALUE | REGISTRY_VIEW,
    ) as key:
        for name, value in (
            ("InstallLocation", str(target.parent)),
            ("UninstallString", uninstall_command(target)),
            ("DisplayName", APP_NAME),
            ("DisplayVersion", APP_VERSION),
            ("DisplayIcon", str(target)),
        ):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def unregister_windows_application(target: Path) -> None:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, APP_KEY, 0, winreg.KEY_READ | REGISTRY_VIEW,
        ) as existing:
            if not owned_registration(existing, target):
                return
        winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, APP_KEY, REGISTRY_VIEW, 0)
    except FileNotFoundError:
        pass
