from typing import Any, cast

import win32con
import win32security

from src.updates.security import (
    UpdateSecurityError,
    normalize_access_mask,
    trusted_sids,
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


def open_install_target(path):
    from contextlib import ExitStack, contextmanager
    from pathlib import Path

    import win32file

    from src.updates.native_fs import (
        close_native_handle,
        create_relative_file,
        open_relative_directory,
        validate_component,
    )
    from src.updates.security import (
        FILE_FLAG_OPEN_REPARSE_POINT,
        require_elevation,
        validate_directory_handle,
    )

    def validate_handle(handle: int) -> None:
        descriptor = win32security.GetSecurityInfo(
            handle,
            win32security.SE_FILE_OBJECT,
            win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
        )
        validate_install_descriptor(descriptor)

    @contextmanager
    def target():
        require_elevation()

        executable = Path(path)

        if (
            not executable.is_absolute()
            or executable.drive.startswith("\\")
            or ".." in executable.parts
            or executable.name.lower() != "autopress.exe"
        ):
            raise UpdateSecurityError("Invalid installation path")

        for component in executable.parts[1:]:
            validate_component(component)

        if win32file.GetDriveType(executable.anchor) != 3:
            raise UpdateSecurityError("Installation requires a fixed local drive")

        with ExitStack() as stack:
            volume = win32file.CreateFile(
                executable.anchor,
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

            for component in executable.parent.parts[1:]:
                parent = open_relative_directory(parent, component)
                stack.callback(close_native_handle, parent)

                validate_directory_handle(parent, strict=False)
                validate_handle(parent)

            handle = create_relative_file(
                parent,
                executable.name,
                existing=True,
                read_only=True,
            )

            stack.callback(close_native_handle, handle)

            information = win32file.GetFileInformationByHandle(handle)
            attributes = information[0]

            if attributes & (
                win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY
            ):
                raise UpdateSecurityError("Invalid executable attributes")

            if information[7] != 1:
                raise UpdateSecurityError("Unexpected executable hard links")

            validate_handle(handle)

            yield parent, handle

    return target()
