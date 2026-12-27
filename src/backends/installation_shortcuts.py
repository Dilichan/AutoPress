from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pythoncom
import win32api
import win32con
import win32security
import win32timezone
from win32com.shell import shell

from src.updates.security import is_elevated


@contextmanager
def desktop_user() -> Iterator[None]:
    """Keep writes to user-controlled folders outside the installer's elevated token."""
    if not is_elevated():
        yield
        return

    process = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(),
        win32con.TOKEN_QUERY | win32con.TOKEN_DUPLICATE | win32con.TOKEN_ADJUST_DEFAULT,
    )
    try:
        user_sid, _ = win32security.GetTokenInformation(process, win32security.TokenUser)
        admins = win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None)
        token = win32security.CreateRestrictedToken(
            process, win32security.DISABLE_MAX_PRIVILEGE, ((admins, 0),), (), ((user_sid, 0),),
        )
        try:
            medium_sid = win32security.ConvertStringSidToSid("S-1-16-8192")
            win32security.SetTokenInformation(
                token, win32security.TokenIntegrityLevel,
                (medium_sid, win32security.SE_GROUP_INTEGRITY),
            )
            win32security.ImpersonateLoggedOnUser(token)
            try:
                yield
            finally:
                win32security.RevertToSelf()
        finally:
            win32api.CloseHandle(token)
    finally:
        win32api.CloseHandle(process)


def shortcut_paths() -> tuple[Path, Path]:
    return (
        Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Programs, 0, None)) / "AutoPress.lnk",
        Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Desktop, 0, None)) / "AutoPress.lnk",
    )


def shell_link() -> Any:
    # PyWin32 converts the timestamps returned with the Shell Link target.
    win32timezone.TimeZoneInfo.utc()
    return pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink,
    )


def write_shortcut(destination: Path, target: Path) -> None:
    link = shell_link()
    link.SetPath(str(target))
    link.SetWorkingDirectory(str(target.parent))
    link.SetDescription("AutoPress")
    with desktop_user():
        if destination.exists():
            if not _matches_shortcut(link, destination, target):
                raise FileExistsError(destination)
            return

        with TemporaryDirectory(prefix="autopress-link-", dir=destination.parent) as staging:
            temporary = Path(staging) / destination.name
            link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(temporary), True)
            # On Windows, rename fails if another file appeared at the destination.
            temporary.rename(destination)


def matches_shortcut(path: Path, target: Path) -> bool:
    link = shell_link()
    with desktop_user():
        return _matches_shortcut(link, path, target)


def _matches_shortcut(link: Any, path: Path, target: Path) -> bool:
    if path.is_symlink():
        return False
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    executable, _ = link.GetPath(shell.SLGP_RAWPATH)
    return Path(executable) == target and not link.GetArguments()


def remove_installation_shortcuts(target: Path) -> None:
    for path in shortcut_paths():
        link = shell_link()
        with desktop_user():
            if path.is_file() and _matches_shortcut(link, path, target):
                path.unlink(missing_ok=True)
