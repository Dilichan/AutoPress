from pathlib import Path
from unittest.mock import call, patch

from src.backends import windows_application as entry


def test_windows_app_entry_points_to_managed_uninstaller() -> None:
    target = Path(r"C:\Program Files\AutoPress\AutoPress.exe")
    with (
        patch.object(entry.winreg, "OpenKey", side_effect=FileNotFoundError),
        patch.object(entry.winreg, "CreateKeyEx") as create,
        patch.object(entry.winreg, "SetValueEx") as save,
    ):
        entry.register_windows_application(target)
    key = create.return_value.__enter__.return_value
    assert call(key, "UninstallString", 0, entry.winreg.REG_SZ,
                r'"C:\Program Files\AutoPress\AutoPress.exe" --uninstall') in save.call_args_list
    assert call(key, "DisplayName", 0, entry.winreg.REG_SZ, "AutoPress") in save.call_args_list


def test_windows_uninstall_entry_is_only_removed_if_it_matches() -> None:
    target = Path(r"C:\Program Files\AutoPress\AutoPress.exe")
    with (
        patch.object(entry.winreg, "OpenKey"),
        patch.object(entry.winreg, "QueryValueEx") as read,
        patch.object(entry.winreg, "DeleteKeyEx") as delete,
    ):
        read.side_effect = [(str(target.parent), 1), ("other.exe", 1)]
        entry.unregister_windows_application(target)
        delete.assert_not_called()
        read.side_effect = [(str(target.parent), 1), (entry.uninstall_command(target), 1)]
        entry.unregister_windows_application(target)
        delete.assert_called_once()
