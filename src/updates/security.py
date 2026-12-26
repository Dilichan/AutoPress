import ctypes
from pathlib import Path
from typing import Any, cast

import ntsecuritycon
import win32api
import win32con
import win32security

FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000

SECURITY_SDDL = "O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
USERS_SID = "S-1-5-32-545"
USERS_READ_EXECUTE = ntsecuritycon.FILE_GENERIC_READ | ntsecuritycon.FILE_GENERIC_EXECUTE


class UpdateSecurityError(RuntimeError):
    pass


def is_elevated() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def require_elevation() -> None:
    if not is_elevated():
        raise UpdateSecurityError("Administrator privileges are required")


def security_descriptor():
    return win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        SECURITY_SDDL,
        win32security.SDDL_REVISION_1,
    )


def reject_reparse_point(path: Path) -> None:
    attributes = win32api.GetFileAttributes(str(path))

    if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
        raise UpdateSecurityError(f"Reparse point is not allowed: {path}")


def trusted_sids() -> frozenset[str]:
    return frozenset(
        {
            "S-1-5-18",
            "S-1-5-32-544",
        }
    )


def validate_directory_acl(path: Path) -> None:
    reject_reparse_point(path)

    if not path.is_dir():
        raise UpdateSecurityError("Expected a directory")

    descriptor = win32security.GetNamedSecurityInfo(
        str(path),
        win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )

    validate_security_descriptor(descriptor)


def validate_security_descriptor(descriptor: Any, *, allow_users_execute: bool = False) -> None:
    owner = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())

    if owner not in trusted_sids():
        raise UpdateSecurityError("Untrusted directory owner")

    control, _ = descriptor.GetSecurityDescriptorControl()

    if not control & win32security.SE_DACL_PROTECTED:
        raise UpdateSecurityError("Directory ACL is not protected")

    dacl = descriptor.GetSecurityDescriptorDacl()
    permissions = dict.fromkeys(trusted_sids(), ntsecuritycon.FILE_ALL_ACCESS)
    if allow_users_execute:
        permissions[USERS_SID] = USERS_READ_EXECUTE

    if dacl is None or dacl.GetAceCount() != len(permissions):
        raise UpdateSecurityError("Unexpected directory ACL")

    found = set()

    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)

        if len(ace) != 3:
            raise UpdateSecurityError("Unexpected ACE structure")

        header, mask, sid = cast(tuple[tuple[int, int], int, Any], ace)
        ace_type, flags = header

        identity = win32security.ConvertSidToStringSid(sid)

        if (
            ace_type != win32security.ACCESS_ALLOWED_ACE_TYPE
            or normalize_access_mask(mask) != permissions.get(identity)
            or flags != (win32con.OBJECT_INHERIT_ACE | win32con.CONTAINER_INHERIT_ACE)
        ):
            raise UpdateSecurityError("Unexpected access rule")

        found.add(identity)

    if found != permissions.keys():
        raise UpdateSecurityError("Missing trusted access rules")


def create_secure_directory(path: Path) -> Path:
    import pywintypes
    import win32file

    require_elevation()

    if not path.is_absolute():
        raise UpdateSecurityError("Expected an absolute path")

    if ".." in path.parts:
        raise UpdateSecurityError("Parent traversal is not allowed")

    for parent in reversed(path.parents):
        reject_reparse_point(parent)

    attributes = pywintypes.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = security_descriptor()
    attributes.bInheritHandle = False

    try:
        win32file.CreateDirectory(str(path), attributes)
    except pywintypes.error as error:
        if error.winerror != 183:
            raise

    validate_directory_acl(path)

    return path


class DirectoryGuard:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._handle: Any = None

    def __enter__(self):
        import win32file

        require_elevation()

        if self._handle is not None:
            raise UpdateSecurityError("Directory guard is already active")

        for parent in reversed(self.path.parents):
            reject_reparse_point(parent)

        handle = win32file.CreateFile(
            str(self.path),
            win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ,
            None,
            win32con.OPEN_EXISTING,
            win32con.FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )

        try:
            information = win32file.GetFileInformationByHandle(int(handle))
            attributes = information[0]

            if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
                raise UpdateSecurityError("Reparse point is not allowed")

            if not attributes & win32con.FILE_ATTRIBUTE_DIRECTORY:
                raise UpdateSecurityError("Expected a directory")

            descriptor = win32security.GetSecurityInfo(
                int(handle),
                win32security.SE_FILE_OBJECT,
                win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
            )
            validate_security_descriptor(descriptor)

        except BaseException:
            handle.Close()
            raise

        self._handle = handle
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def close(self) -> None:
        if self._handle is not None:
            self._handle.Close()
            self._handle = None


def get_program_data() -> Path:
    from win32com.shell import shell

    path = Path(
        shell.SHGetKnownFolderPath(
            shell.FOLDERID_ProgramData,
            0,
            None,
        )
    )

    if not path.is_absolute() or path.drive.startswith("\\"):
        raise UpdateSecurityError("Invalid ProgramData path")

    if ".." in path.parts:
        raise UpdateSecurityError("Invalid ProgramData path")

    for directory in (*reversed(path.parents), path):
        reject_reparse_point(directory)

    return path


def get_secure_update_root() -> Path:
    return get_program_data() / "AutoPress"


class DirectoryChainGuard:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._handles: list[Any] = []
        self._guard: DirectoryGuard | None = None

    def __enter__(self):
        import win32file

        require_elevation()

        if self._handles or self._guard is not None:
            raise UpdateSecurityError("Directory chain is already active")

        if not self.path.is_absolute():
            raise UpdateSecurityError("Expected an absolute path")

        if self.path.drive.startswith("\\") or ".." in self.path.parts:
            raise UpdateSecurityError("Invalid directory path")

        try:
            for parent in reversed(self.path.parents):
                handle = win32file.CreateFile(
                    str(parent),
                    win32con.GENERIC_READ,
                    win32con.FILE_SHARE_READ,
                    None,
                    win32con.OPEN_EXISTING,
                    win32con.FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
                    None,
                )

                self._handles.append(handle)

                attributes = win32file.GetFileInformationByHandle(int(handle))[0]

                if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise UpdateSecurityError(f"Reparse point is not allowed: {parent}")

                if not attributes & win32con.FILE_ATTRIBUTE_DIRECTORY:
                    raise UpdateSecurityError(f"Expected a directory: {parent}")

                descriptor = win32security.GetSecurityInfo(
                    int(handle),
                    win32security.SE_FILE_OBJECT,
                    win32security.OWNER_SECURITY_INFORMATION
                    | win32security.DACL_SECURITY_INFORMATION,
                )
                validate_parent_descriptor(descriptor)

            self._guard = DirectoryGuard(self.path)
            self._guard.__enter__()

        except BaseException:
            self.close()
            raise

        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def close(self) -> None:
        try:
            if self._guard is not None:
                self._guard.close()
        finally:
            self._guard = None

            while self._handles:
                self._handles.pop().Close()


def validate_parent_descriptor(descriptor: Any) -> None:
    trusted = trusted_sids() | {
        "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464",
    }

    owner = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())

    if owner not in trusted:
        raise UpdateSecurityError("Untrusted parent directory owner")

    dacl = descriptor.GetSecurityDescriptorDacl()

    if dacl is None:
        raise UpdateSecurityError("Parent directory has no DACL")

    dangerous_mask = (
        0x00010000  # DELETE
        | 0x00000040  # FILE_DELETE_CHILD
        | 0x00040000  # WRITE_DAC
        | 0x00080000  # WRITE_OWNER
        | 0x10000000  # GENERIC_ALL
    )

    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)

        if len(ace) != 3:
            raise UpdateSecurityError("Unsupported parent ACE")

        header, mask, sid = cast(tuple[tuple[int, int], int, Any], ace)
        ace_type, flags = header

        if flags & win32con.INHERIT_ONLY_ACE:
            continue

        if ace_type == win32security.ACCESS_DENIED_ACE_TYPE:
            continue

        if ace_type != win32security.ACCESS_ALLOWED_ACE_TYPE:
            raise UpdateSecurityError("Unsupported parent access rule")

        identity = win32security.ConvertSidToStringSid(sid)

        if identity not in trusted and normalize_access_mask(mask) & dangerous_mask:
            raise UpdateSecurityError(f"Unsafe parent directory permissions: {identity}")


def normalize_access_mask(mask: int) -> int:
    mapping = (
        ntsecuritycon.FILE_GENERIC_READ,
        ntsecuritycon.FILE_GENERIC_WRITE,
        ntsecuritycon.FILE_GENERIC_EXECUTE,
        ntsecuritycon.FILE_ALL_ACCESS,
    )

    return win32security.MapGenericMask(mask, mapping)


def prepare_update_storage() -> Path:
    with open_update_storage() as (root, handles):
        return root


def validate_directory_handle(
    handle: int,
    *,
    strict: bool = True,
    allow_users_execute: bool = False,
) -> None:
    import win32file

    attributes = win32file.GetFileInformationByHandle(handle)[0]

    if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
        raise UpdateSecurityError("Reparse point is not allowed")

    if not attributes & win32con.FILE_ATTRIBUTE_DIRECTORY:
        raise UpdateSecurityError("Expected a directory")

    descriptor = win32security.GetSecurityInfo(
        handle,
        win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )

    if strict:
        validate_security_descriptor(descriptor, allow_users_execute=allow_users_execute)
    else:
        validate_parent_descriptor(descriptor)


def ensure_relative_directory(
    parent_handle: int,
    name: str,
    *,
    allow_write_sharing: bool = False,
    allow_users_execute: bool = False,
) -> int:
    from src.updates.native_fs import (
        close_native_handle,
        create_relative_directory,
        open_relative_directory,
    )

    require_elevation()

    try:
        sddl = SECURITY_SDDL + ("(A;OICI;GRGX;;;BU)" if allow_users_execute else "")
        handle = create_relative_directory(
            parent_handle,
            name,
            sddl,
            allow_write_sharing=allow_write_sharing,
        )
    except OSError as error:
        if error.winerror not in (80, 183):
            raise

        handle = open_relative_directory(
            parent_handle, name, allow_write_sharing=allow_write_sharing
        )

    try:
        validate_directory_handle(handle, allow_users_execute=allow_users_execute)
    except BaseException:
        close_native_handle(handle)
        raise

    return handle


def open_update_storage(*, updater_write_sharing: bool = False):
    from contextlib import ExitStack, contextmanager

    import win32file

    from src.updates.native_fs import (
        close_native_handle,
        open_relative_directory,
    )

    @contextmanager
    def storage():
        require_elevation()
        program_data = get_program_data()

        with ExitStack() as stack:
            volume = win32file.CreateFile(
                program_data.anchor,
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

            for component in program_data.parts[1:]:
                parent = open_relative_directory(parent, component)
                stack.callback(close_native_handle, parent)
                validate_directory_handle(parent, strict=False)

            root = ensure_relative_directory(parent, "AutoPress")
            stack.callback(close_native_handle, root)

            handles: dict[str, int] = {}

            for name in ("updates", "backup", "updater"):
                handle = ensure_relative_directory(
                    root, name, allow_write_sharing=updater_write_sharing and name == "updater"
                )
                stack.callback(close_native_handle, handle)
                handles[name] = handle

            yield program_data / "AutoPress", handles

    return storage()


def validate_file_handle(handle: int, *, allow_users_execute: bool = False) -> None:
    import win32file

    information = win32file.GetFileInformationByHandle(handle)
    attributes = information[0]

    if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
        raise UpdateSecurityError("File reparse point is not allowed")

    if attributes & win32con.FILE_ATTRIBUTE_DIRECTORY:
        raise UpdateSecurityError("Expected a regular file")

    if information[7] != 1:
        raise UpdateSecurityError("Unexpected hard link count")

    descriptor = win32security.GetSecurityInfo(
        handle,
        win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )

    owner = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())

    if owner not in trusted_sids():
        raise UpdateSecurityError("Untrusted file owner")

    dacl = descriptor.GetSecurityDescriptorDacl()
    counts = (2, 3) if allow_users_execute else (2,)
    if dacl is None or dacl.GetAceCount() not in counts:
        raise UpdateSecurityError("Unexpected file ACL")

    permissions = dict.fromkeys(trusted_sids(), ntsecuritycon.FILE_ALL_ACCESS)
    if dacl.GetAceCount() == 3:
        permissions[USERS_SID] = USERS_READ_EXECUTE
    found = set()

    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)

        if len(ace) != 3:
            raise UpdateSecurityError("Unexpected file ACE")

        header, mask, sid = cast(
            tuple[tuple[int, int], int, Any],
            ace,
        )

        ace_type, flags = header
        identity = win32security.ConvertSidToStringSid(sid)

        if (
            ace_type != win32security.ACCESS_ALLOWED_ACE_TYPE
            or normalize_access_mask(mask) != permissions.get(identity)
            or flags & win32con.INHERIT_ONLY_ACE
        ):
            raise UpdateSecurityError("Unsafe file permissions")

        found.add(identity)

    if found != permissions.keys():
        raise UpdateSecurityError("Missing trusted file permissions")
