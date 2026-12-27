import sys
from pathlib import Path

import pytest

from src.backends import installation_shortcuts as shortcuts


def test_removal_only_deletes_shortcuts_to_this_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = Path(sys.executable)
    menu = tmp_path / "Menu.lnk"
    desktop = tmp_path / "Desktop.lnk"
    other = tmp_path / "another.exe"
    other.touch()
    shortcuts.write_shortcut(menu, target)
    shortcuts.write_shortcut(menu, target)
    shortcuts.write_shortcut(desktop, other)
    with pytest.raises(FileExistsError):
        shortcuts.write_shortcut(desktop, target)
    monkeypatch.setattr(shortcuts, "shortcut_paths", lambda: (menu, desktop))
    monkeypatch.setattr(shortcuts, "is_elevated", lambda: False)
    shortcuts.remove_installation_shortcuts(target)
    assert not menu.exists()
    assert shortcuts.matches_shortcut(desktop, other)
