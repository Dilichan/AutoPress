import hashlib
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

from src.updates import removal
from src.updates.file_copy import FileDigest
from src.updates.install_identity import InstallIdentity
from src.updates.security import UpdateSecurityError


@pytest.mark.parametrize("failure", [None, "directory", "digest"])
def test_uninstall_revalidates_target_and_preserves_unrelated_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None,
):
    target = tmp_path / "installed" / "AutoPress.exe"
    target.parent.mkdir()
    target.write_bytes(b"changed" if failure == "digest" else b"original")
    unrelated = target.parent / "keep.txt"
    unrelated.write_bytes(b"keep")
    recording = tmp_path / "recording.json"
    recording.write_bytes(b"macro")
    identity = InstallIdentity(install_path=str(target), volume_serial=1, directory_file_id=2)
    expected = FileDigest(8, hashlib.sha256(b"original").hexdigest())
    directory_error = UpdateSecurityError("directory changed") if failure == "directory" else None
    capture = Mock(side_effect=directory_error)
    remove_tasks = Mock()
    remove_updates = Mock()
    mark = Mock()
    monkeypatch.setattr(removal, "update_mutex", lambda **kwargs: nullcontext(True))
    monkeypatch.setattr(removal, "ensure_no_pending_installations", Mock())
    monkeypatch.setattr(removal, "open_install_directory", lambda *args, **kwargs: nullcontext(1))
    monkeypatch.setattr(removal, "verify_install_identity", capture)
    monkeypatch.setattr(removal, "wait_for_executable_release", lambda path: True)
    monkeypatch.setattr(
        removal, "open_relative_binary_file", lambda *args, **kwargs: target.open("rb"),
    )
    monkeypatch.setattr(removal, "validate_install_binary", Mock())
    monkeypatch.setattr(removal, "remove_installation_tasks", remove_tasks)
    monkeypatch.setattr(removal, "remove_protected_file", Mock())
    monkeypatch.setattr(removal, "clean_completed_updates", remove_updates)
    monkeypatch.setattr(removal, "mark_file_for_deletion", mark)

    if failure is None:
        removal.remove_managed_installation(target, identity, expected)
        remove_tasks.assert_called_once_with(target)
        remove_updates.assert_called_once_with(identity)
        mark.assert_called_once()
    else:
        with pytest.raises(UpdateSecurityError, match="changed"):
            removal.remove_managed_installation(target, identity, expected)
        remove_tasks.assert_not_called()
        remove_updates.assert_not_called()
        mark.assert_not_called()

    assert unrelated.read_bytes() == b"keep"
    assert recording.read_bytes() == b"macro"


def test_portable_cannot_start_removal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(removal.sys, "frozen", True, raising=False)
    monkeypatch.setattr(removal.sys, "executable", str(tmp_path / "AutoPress.exe"))
    target = tmp_path / "managed" / "AutoPress.exe"
    monkeypatch.setattr(removal, "managed_executable", lambda: target)
    with pytest.raises(UpdateSecurityError, match="Managed installation required"):
        removal.request_removal()


def test_uninstall_helper_requires_authenticated_parent_and_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    target = tmp_path / "managed" / "AutoPress.exe"
    remove = Mock()
    validate_parent = Mock(side_effect=UpdateSecurityError("parent mismatch"))
    verify_target = Mock(return_value=(Mock(), Mock()))
    approve = Mock(return_value=False)
    monkeypatch.setattr(removal.sys, "frozen", True, raising=False)
    monkeypatch.setattr(removal, "managed_executable", lambda: target)
    monkeypatch.setattr(removal, "helper_mutex", lambda: nullcontext(True))
    monkeypatch.setattr(removal, "open_process_for_wait", lambda pid: nullcontext(1))
    monkeypatch.setattr(removal, "validate_parent_process", validate_parent)
    monkeypatch.setattr(removal, "capture_removal_target", verify_target)
    monkeypatch.setattr(removal, "wait_for_approval", approve)
    monkeypatch.setattr(removal, "remove_managed_installation", remove)
    monkeypatch.setattr(removal.win32file, "MoveFileEx", Mock())

    identifier = "1" * 32
    with pytest.raises(UpdateSecurityError, match="parent mismatch"):
        removal.run_removal_helper(identifier, 1)
    verify_target.assert_not_called()
    approve.assert_not_called()

    validate_parent.side_effect = None
    with pytest.raises(UpdateSecurityError, match="approval timed out"):
        removal.run_removal_helper(identifier, 1)
    verify_target.assert_called_once_with(target, identifier)
    remove.assert_not_called()
