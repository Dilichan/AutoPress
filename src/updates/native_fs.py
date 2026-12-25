import ctypes
from ctypes import wintypes

OBJ_CASE_INSENSITIVE = 0x00000040
OBJ_DONT_REPARSE = 0x00001000

FILE_OPEN = 0x00000001
FILE_CREATE = 0x00000002
FILE_OPEN_IF = 0x00000003

FILE_DIRECTORY_FILE = 0x00000001
FILE_SYNCHRONOUS_IO_NONALERT = 0x00000020
FILE_NON_DIRECTORY_FILE = 0x00000040
FILE_OPEN_REPARSE_POINT = 0x00200000

SYNCHRONIZE = 0x00100000


class UnicodeString(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT),
        ("MaximumLength", wintypes.USHORT),
        ("Buffer", wintypes.LPWSTR),
    ]


class ObjectAttributes(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.ULONG),
        ("RootDirectory", wintypes.HANDLE),
        ("ObjectName", ctypes.POINTER(UnicodeString)),
        ("Attributes", wintypes.ULONG),
        ("SecurityDescriptor", ctypes.c_void_p),
        ("SecurityQualityOfService", ctypes.c_void_p),
    ]


class IoStatusValue(ctypes.Union):
    _fields_ = [
        ("Status", wintypes.LONG),
        ("Pointer", ctypes.c_void_p),
    ]


class IoStatusBlock(ctypes.Structure):
    _fields_ = [
        ("Value", IoStatusValue),
        ("Information", ctypes.c_size_t),
    ]


ntdll = ctypes.WinDLL("ntdll")

NtCreateFile = ntdll.NtCreateFile
NtCreateFile.argtypes = [
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.ULONG,
    ctypes.POINTER(ObjectAttributes),
    ctypes.POINTER(IoStatusBlock),
    ctypes.c_void_p,
    wintypes.ULONG,
    wintypes.ULONG,
    wintypes.ULONG,
    wintypes.ULONG,
    ctypes.c_void_p,
    wintypes.ULONG,
]
NtCreateFile.restype = wintypes.LONG

NtClose = ntdll.NtClose
NtClose.argtypes = [wintypes.HANDLE]
NtClose.restype = wintypes.LONG

RtlNtStatusToDosError = ntdll.RtlNtStatusToDosError
RtlNtStatusToDosError.argtypes = [wintypes.LONG]
RtlNtStatusToDosError.restype = wintypes.ULONG


def check_ntstatus(status: int) -> None:
    status = ctypes.c_int32(status).value

    if status < 0:
        error = RtlNtStatusToDosError(status)
        raise ctypes.WinError(error)


def validate_component(name: str) -> str:
    if not name or name in (".", ".."):
        raise ValueError("Invalid path component")

    if any(char in '<>:"/\\|?*' or ord(char) < 32 for char in name):
        raise ValueError("Invalid character in path component")

    if name.endswith((" ", ".")):
        raise ValueError("Invalid trailing character")

    reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CONIN$",
        "CONOUT$",
        *(f"COM{i}" for i in "123456789¹²³"),
        *(f"LPT{i}" for i in "123456789¹²³"),
    }

    if name.split(".", 1)[0].rstrip(" ").upper() in reserved:
        raise ValueError("Reserved Windows filename")

    if len(name.encode("utf-16-le")) > 510:
        raise ValueError("Path component is too long")

    return name


def open_relative_directory(
    parent_handle: int, name: str, *, allow_write_sharing: bool = False
) -> int:
    validate_component(name)

    if not parent_handle:
        raise ValueError("Invalid parent handle")

    encoded = name.encode("utf-16-le")
    buffer = ctypes.create_unicode_buffer(name)

    unicode_name = UnicodeString(
        len(encoded),
        ctypes.sizeof(buffer),
        ctypes.cast(buffer, wintypes.LPWSTR),
    )

    attributes = ObjectAttributes(
        ctypes.sizeof(ObjectAttributes),
        parent_handle,
        ctypes.pointer(unicode_name),
        OBJ_CASE_INSENSITIVE | OBJ_DONT_REPARSE,
        None,
        None,
    )

    handle = wintypes.HANDLE()
    io_status = IoStatusBlock()

    status = NtCreateFile(
        ctypes.byref(handle),
        0x00120089,
        ctypes.byref(attributes),
        ctypes.byref(io_status),
        None,
        0,
        0x00000003 if allow_write_sharing else 0x00000001,
        FILE_OPEN,
        FILE_DIRECTORY_FILE | FILE_SYNCHRONOUS_IO_NONALERT,
        None,
        0,
    )

    check_ntstatus(status)

    if handle.value is None:
        raise RuntimeError("NtCreateFile returned an invalid handle")

    return handle.value


def close_native_handle(handle: int) -> None:
    check_ntstatus(NtClose(handle))


advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ConvertSecurityDescriptor = advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW
ConvertSecurityDescriptor.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(wintypes.ULONG),
]
ConvertSecurityDescriptor.restype = wintypes.BOOL

IsValidSecurityDescriptor = advapi32.IsValidSecurityDescriptor
IsValidSecurityDescriptor.argtypes = [ctypes.c_void_p]
IsValidSecurityDescriptor.restype = wintypes.BOOL

LocalFree = kernel32.LocalFree
LocalFree.argtypes = [ctypes.c_void_p]
LocalFree.restype = ctypes.c_void_p


def create_relative_directory(
    parent_handle: int,
    name: str,
    sddl: str,
    *,
    allow_write_sharing: bool = False,
) -> int:
    validate_component(name)

    if not parent_handle:
        raise ValueError("Invalid parent handle")

    descriptor = ctypes.c_void_p()

    if not ConvertSecurityDescriptor(
        sddl,
        1,
        ctypes.byref(descriptor),
        None,
    ):
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        if not IsValidSecurityDescriptor(descriptor):
            raise ValueError("Invalid security descriptor")

        encoded = name.encode("utf-16-le")
        buffer = ctypes.create_unicode_buffer(name)

        unicode_name = UnicodeString(
            len(encoded),
            ctypes.sizeof(buffer),
            ctypes.cast(buffer, wintypes.LPWSTR),
        )

        attributes = ObjectAttributes(
            ctypes.sizeof(ObjectAttributes),
            parent_handle,
            ctypes.pointer(unicode_name),
            OBJ_CASE_INSENSITIVE | OBJ_DONT_REPARSE,
            descriptor.value,
            None,
        )

        handle = wintypes.HANDLE()
        io_status = IoStatusBlock()

        status = NtCreateFile(
            ctypes.byref(handle),
            0x00120089,
            ctypes.byref(attributes),
            ctypes.byref(io_status),
            None,
            0,
            0x00000003 if allow_write_sharing else 0x00000001,
            FILE_CREATE,
            FILE_DIRECTORY_FILE | FILE_SYNCHRONOUS_IO_NONALERT,
            None,
            0,
        )

        check_ntstatus(status)

        if not handle.value:
            raise RuntimeError("Invalid directory handle")

        return handle.value

    finally:
        LocalFree(descriptor)


def create_relative_file(
    parent_handle: int,
    name: str,
    *,
    existing: bool = False,
    read_only: bool = False,
) -> int:
    if read_only and not existing:
        raise ValueError("Read-only mode requires an existing file")
    validate_component(name)

    if not parent_handle:
        raise ValueError("Invalid parent handle")

    encoded = name.encode("utf-16-le")
    buffer = ctypes.create_unicode_buffer(name)

    unicode_name = UnicodeString(
        len(encoded),
        ctypes.sizeof(buffer),
        ctypes.cast(buffer, wintypes.LPWSTR),
    )

    attributes = ObjectAttributes(
        ctypes.sizeof(ObjectAttributes),
        parent_handle,
        ctypes.pointer(unicode_name),
        OBJ_CASE_INSENSITIVE | OBJ_DONT_REPARSE,
        None,
        None,
    )

    handle = wintypes.HANDLE()
    io_status = IoStatusBlock()

    status = NtCreateFile(
        ctypes.byref(handle),
        0x00120089 if read_only else 0x0013019F,
        ctypes.byref(attributes),
        ctypes.byref(io_status),
        None,
        0x00000080,
        0x00000001 if read_only else 0,
        FILE_OPEN if existing else FILE_CREATE,
        FILE_NON_DIRECTORY_FILE | FILE_SYNCHRONOUS_IO_NONALERT,
        None,
        0,
    )

    check_ntstatus(status)

    if not handle.value:
        raise RuntimeError("Invalid file handle")

    return handle.value


def open_relative_binary_file(
    parent_handle: int, name: str, *, existing: bool = False, read_only: bool = False
):
    import msvcrt
    import os

    handle = create_relative_file(parent_handle, name, existing=existing, read_only=read_only)

    try:
        descriptor = msvcrt.open_osfhandle(
            handle,
            (os.O_RDONLY if read_only else os.O_RDWR) | os.O_BINARY,
        )
    except BaseException:
        close_native_handle(handle)
        raise

    try:
        return os.fdopen(descriptor, "rb" if read_only else ("r+b" if existing else "w+b"))
    except BaseException:
        os.close(descriptor)
        raise


class FileDispositionInfo(ctypes.Structure):
    _fields_ = [
        ("DeleteFile", wintypes.BOOL),
    ]


SetFileInformationByHandle = kernel32.SetFileInformationByHandle
SetFileInformationByHandle.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
]
SetFileInformationByHandle.restype = wintypes.BOOL


def mark_file_for_deletion(handle: int) -> None:
    if not handle:
        raise ValueError("Invalid file handle")

    information = FileDispositionInfo(True)

    if not SetFileInformationByHandle(
        handle,
        4,
        ctypes.byref(information),
        ctypes.sizeof(information),
    ):
        raise ctypes.WinError(ctypes.get_last_error())


class FileRenameInfo(ctypes.Structure):
    _fields_ = [
        ("ReplaceIfExists", ctypes.c_ubyte),
        ("RootDirectory", wintypes.HANDLE),
        ("FileNameLength", wintypes.DWORD),
        ("FileName", wintypes.WCHAR * 1),
    ]


def rename_relative_file(
    handle: int,
    parent_handle: int,
    name: str,
    *,
    replace: bool = False,
) -> None:
    validate_component(name)

    if not handle or not parent_handle:
        raise ValueError("Invalid rename handle")

    encoded = name.encode("utf-16-le")
    offset = FileRenameInfo.FileName.offset
    size = max(
        ctypes.sizeof(FileRenameInfo),
        offset + len(encoded) + 2,
    )

    buffer = ctypes.create_string_buffer(size)
    information = FileRenameInfo.from_buffer(buffer)

    information.ReplaceIfExists = int(replace)
    information.RootDirectory = parent_handle
    information.FileNameLength = len(encoded)

    ctypes.memmove(
        ctypes.addressof(buffer) + offset,
        encoded,
        len(encoded),
    )

    io_status = IoStatusBlock()

    status = NtSetInformationFile(
        handle,
        ctypes.byref(io_status),
        ctypes.byref(buffer),
        size,
        10,
    )

    check_ntstatus(status)


NtSetInformationFile = ntdll.NtSetInformationFile
NtSetInformationFile.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(IoStatusBlock),
    ctypes.c_void_p,
    wintypes.ULONG,
    wintypes.ULONG,
]
NtSetInformationFile.restype = wintypes.LONG
