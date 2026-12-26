import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, cast

import win32con
import win32file
import win32security

from src.updates.security import (
    UpdateSecurityError,
    normalize_access_mask,
    trusted_sids,
    validate_file_handle,
    validate_parent_descriptor,
)

TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"

UNSAFE_WRITE_MASK = (
    0x00000002
    | 0x00000004
    | 0x00000010
    | 0x00000040
    | 0x00000100
    | 0x00010000
    | 0x00040000
    | 0x00080000
)


def validate_install_descriptor(descriptor: Any) -> None:
    validate_parent_descriptor(descriptor)

    trusted = trusted_sids() | {TRUSTED_INSTALLER}
    dacl = descriptor.GetSecurityDescriptorDacl()

    if dacl is None:
        raise UpdateSecurityError("Installation target has no DACL")

    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)

        if len(ace) != 3:
            raise UpdateSecurityError("Unsupported installation ACE")

        header, mask, sid = cast(tuple[tuple[int, int], int, Any], ace)

        ace_type, flags = header

        if flags & win32con.INHERIT_ONLY_ACE:
            continue

        if ace_type == win32security.ACCESS_DENIED_ACE_TYPE:
            continue

        if ace_type != win32security.ACCESS_ALLOWED_ACE_TYPE:
            raise UpdateSecurityError("Unsupported installation access rule")

        identity = win32security.ConvertSidToStringSid(sid)

        if identity not in trusted and normalize_access_mask(mask) & UNSAFE_WRITE_MASK:
            raise UpdateSecurityError(f"Unsafe installation permissions: {identity}")


def validate_install_handle(handle: int) -> None:
    descriptor = win32security.GetSecurityInfo(
        handle,
        win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )
    validate_install_descriptor(descriptor)


@contextmanager
def open_protected_directory(
    path: Path, *, allow_write_sharing: bool = False
) -> Iterator[int]:
    from src.updates.native_fs import (
        close_native_handle,
        open_relative_directory,
        validate_component,
    )
    from src.updates.security import (
        FILE_FLAG_OPEN_REPARSE_POINT,
        require_elevation,
        validate_directory_handle,
    )

    require_elevation()
    if not path.is_absolute() or path.drive.startswith("\\") or len(path.parts) < 2:
        raise UpdateSecurityError("Invalid installation directory")

    components = path.parts[1:]
    for component in components:
        validate_component(component)
    if win32file.GetDriveType(path.anchor) != 3:
        raise UpdateSecurityError("Installation requires a fixed local drive")

    with ExitStack() as stack:
        volume = win32file.CreateFile(
            path.anchor,
            win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ,
            None,
            win32con.OPEN_EXISTING,
            win32con.FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
        stack.callback(volume.Close)
        parent = int(volume)
        validate_directory_handle(parent, strict=False)

        for index, component in enumerate(components):
            parent = open_relative_directory(
                parent,
                component,
                allow_write_sharing=(allow_write_sharing and index == len(components) - 1),
            )
            stack.callback(close_native_handle, parent)
            validate_directory_handle(parent, strict=False)
            validate_install_handle(parent)

        yield parent


@contextmanager
def open_install_directory(path: Path, *, allow_write_sharing: bool = False) -> Iterator[int]:
    executable = Path(path)
    if executable.name.lower() != "autopress.exe" or len(executable.parts) < 3:
        raise UpdateSecurityError("Invalid installation path")
    with open_protected_directory(executable.parent, allow_write_sharing=allow_write_sharing) as fd:
        yield fd


def validate_install_binary(handle: int) -> None:
    validate_file_handle(handle, allow_users_execute=True)


def open_install_executable(parent: int):
    from contextlib import contextmanager

    import win32file

    from src.updates.native_fs import (
        close_native_handle,
        create_relative_file,
    )
    from src.updates.security import require_elevation

    @contextmanager
    def executable():
        require_elevation()

        handle = create_relative_file(
            parent,
            "AutoPress.exe",
            existing=True,
            read_only=True,
        )

        try:
            information = win32file.GetFileInformationByHandle(handle)
            attributes = information[0]

            if attributes & (
                win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY
            ):
                raise UpdateSecurityError("Invalid executable attributes")

            if information[7] != 1:
                raise UpdateSecurityError("Unexpected executable hard links")

            validate_install_handle(handle)

            yield handle

        finally:
            close_native_handle(handle)

    return executable()


def open_install_target(path):
    from contextlib import contextmanager

    @contextmanager
    def target():
        with open_install_directory(path) as parent:
            with open_install_executable(parent) as handle:
                yield parent, handle

    return target()


def supports_self_update() -> bool:
    import logging

    if not getattr(sys, "frozen", False):
        return False

    try:
        with open_install_target(Path(sys.executable)) as (_, handle):
            validate_install_binary(handle)

        return True

    except Exception:
        logging.getLogger("autopress.updates").warning(
            "Automatic installation unavailable",
            exc_info=True,
        )
        return False
