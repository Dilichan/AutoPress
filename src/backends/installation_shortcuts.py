from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pythoncom
import win32api
import win32con
import win32security
from win32com.shell import shell

from src.updates.security import is_elevated


@contextmanager
def desktop_user() -> Iterator[None]:
    """Keep writes to user-controlled folders outside the installer's elevated token."""
    if not is_elevated():
        yield
        return

    process = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        token = win32security.GetTokenInformation(process, win32security.TokenLinkedToken)
        try:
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
    return pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink,
    )


def write_shortcut(destination: Path, target: Path) -> None:
    if destination.exists():
        if not matches_shortcut(destination, target):
            raise FileExistsError(destination)
        return

    with TemporaryDirectory(prefix="autopress-link-", dir=destination.parent) as staging:
        link = shell_link()
        link.SetPath(str(target))
        link.SetWorkingDirectory(str(target.parent))
        link.SetDescription("AutoPress")
        temporary = Path(staging) / destination.name
        link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(temporary), True)
        # On Windows, rename fails if another file appeared at the destination.
        temporary.rename(destination)


def matches_shortcut(path: Path, target: Path) -> bool:
    if path.is_symlink():
        return False
    link = shell_link()
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    executable, _ = link.GetPath(shell.SLGP_RAWPATH)
    return Path(executable) == target and not link.GetArguments()


def remove_installation_shortcuts(target: Path) -> None:
    with desktop_user():
        for path in shortcut_paths():
            if path.is_file() and matches_shortcut(path, target):
                path.unlink(missing_ok=True)
