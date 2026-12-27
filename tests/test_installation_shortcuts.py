import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from src.backends import installation_shortcuts as shortcuts
from src.updates import installation_options as setup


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


def test_known_folders_are_resolved_before_lowering_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = (tmp_path / "Menu.lnk", tmp_path / "Desktop.lnk")
    impersonating = False

    @contextmanager
    def desktop_user():
        nonlocal impersonating
        impersonating = True
        try:
            yield
        finally:
            impersonating = False

    def folders():
        assert not impersonating
        return paths

    for module in (setup, shortcuts):
        monkeypatch.setattr(module, "shortcut_paths", folders)
    monkeypatch.setattr(shortcuts, "desktop_user", desktop_user)

    target = Path(sys.executable)
    assert setup.apply_installation_options(
        target, setup.InstallationOptions.START_MENU | setup.InstallationOptions.DESKTOP,
    ) == []
    assert all(shortcuts.matches_shortcut(path, target) for path in paths)
    shortcuts.remove_installation_shortcuts(target)
    assert not any(path.exists() for path in paths)
