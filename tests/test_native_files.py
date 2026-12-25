import msvcrt
from pathlib import Path

import pytest
import win32con
import win32file

from src.updates.native_fs import (
    mark_file_for_deletion,
    open_relative_binary_file,
)


@pytest.fixture
def directory_handle(tmp_path: Path):
    handle = win32file.CreateFile(
        str(tmp_path),
        win32con.GENERIC_READ,
        win32con.FILE_SHARE_READ,
        None,
        win32con.OPEN_EXISTING,
        win32con.FILE_FLAG_BACKUP_SEMANTICS,
        None,
    )

    try:
        yield int(handle)
    finally:
        handle.Close()


def test_relative_file_write_read(directory_handle: int) -> None:
    with open_relative_binary_file(directory_handle, "test.bin") as file:
        file.write(b"AutoPress")
        file.flush()
        file.seek(0)

        assert file.read() == b"AutoPress"


def test_relative_file_rejects_overwrite(directory_handle: int) -> None:
    with open_relative_binary_file(directory_handle, "test.bin") as file:
        file.write(b"Original")

    with pytest.raises(OSError):
        with open_relative_binary_file(directory_handle, "test.bin"):
            pass


def test_relative_file_deletion(
    directory_handle: int,
    tmp_path: Path,
) -> None:
    with open_relative_binary_file(directory_handle, "test.bin") as file:
        file.write(b"Temporary")
        file.flush()

        mark_file_for_deletion(msvcrt.get_osfhandle(file.fileno()))

    assert not (tmp_path / "test.bin").exists()


@pytest.mark.parametrize("name", ["../test.bin", "file:stream", "CON"])
def test_relative_file_rejects_invalid_name(
    directory_handle: int,
    name: str,
) -> None:
    with pytest.raises(ValueError):
        with open_relative_binary_file(directory_handle, name):
            pass


def test_reopen_existing_file(directory_handle: int) -> None:
    with open_relative_binary_file(directory_handle, "existing.bin") as file:
        file.write(b"Original content")

    with open_relative_binary_file(directory_handle, "existing.bin", existing=True) as file:
        assert file.read() == b"Original content"


def test_reopen_missing_file(
    directory_handle: int,
    tmp_path: Path,
) -> None:
    with pytest.raises(OSError):
        with open_relative_binary_file(directory_handle, "missing.bin", existing=True):
            pass

    assert not (tmp_path / "missing.bin").exists()


def test_reopen_and_delete(
    directory_handle: int,
    tmp_path: Path,
) -> None:
    with open_relative_binary_file(directory_handle, "delete.bin") as file:
        file.write(b"Temporary update")

    with open_relative_binary_file(directory_handle, "delete.bin", existing=True) as file:
        mark_file_for_deletion(msvcrt.get_osfhandle(file.fileno()))

    assert not (tmp_path / "delete.bin").exists()


def test_reopen_exclusively(directory_handle: int) -> None:
    with open_relative_binary_file(directory_handle, "locked.bin"):
        with pytest.raises(OSError):
            with open_relative_binary_file(directory_handle, "locked.bin", existing=True):
                pass
