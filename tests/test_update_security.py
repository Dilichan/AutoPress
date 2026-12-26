import ntsecuritycon
import pytest
import win32security

from src.updates.security import (
    SECURITY_SDDL,
    UpdateSecurityError,
    normalize_access_mask,
    validate_parent_descriptor,
    validate_security_descriptor,
)


def descriptor(sddl: str):
    return win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        sddl,
        win32security.SDDL_REVISION_1,
    )


def test_secure_descriptor() -> None:
    validate_security_descriptor(descriptor(SECURITY_SDDL))


def test_managed_directory_permissions_allow_read_and_execute_only() -> None:
    public_read = descriptor(SECURITY_SDDL + "(A;OICI;GRGX;;;BU)")
    validate_security_descriptor(public_read, allow_users_execute=True)

    with pytest.raises(UpdateSecurityError):
        validate_security_descriptor(public_read)

    user_write = descriptor(SECURITY_SDDL + "(A;OICI;GRGWGX;;;BU)")
    with pytest.raises(UpdateSecurityError):
        validate_security_descriptor(user_write, allow_users_execute=True)


@pytest.mark.parametrize(
    "sddl",
    [
        "O:BUD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)",
        "O:BAD:(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)",
        "O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;;FR;;;BU)",
        "O:BAD:P(A;OICI;FA;;;SY)",
        "O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FR;;;BA)",
    ],
)
def test_reject_insecure_descriptor(sddl: str) -> None:
    with pytest.raises(UpdateSecurityError):
        validate_security_descriptor(descriptor(sddl))


@pytest.mark.parametrize(
    ("mask", "expected"),
    [
        (0x80000000, ntsecuritycon.FILE_GENERIC_READ),
        (0x40000000, ntsecuritycon.FILE_GENERIC_WRITE),
        (0x20000000, ntsecuritycon.FILE_GENERIC_EXECUTE),
        (0x10000000, ntsecuritycon.FILE_ALL_ACCESS),
    ],
)
def test_normalize_access_mask(mask: int, expected: int) -> None:
    assert normalize_access_mask(mask) == expected


@pytest.mark.parametrize(
    "permission",
    ["SD", "0x00000040", "WD", "WO", "GA"],
)
def test_reject_dangerous_parent_permissions(permission: str) -> None:
    sddl = f"O:SYD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;{permission};;;BU)"

    with pytest.raises(UpdateSecurityError):
        validate_parent_descriptor(descriptor(sddl))


def test_accept_parent_read_permissions() -> None:
    validate_parent_descriptor(descriptor("O:SYD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FR;;;BU)"))


def test_ignore_inherit_only_permissions() -> None:
    validate_parent_descriptor(descriptor("O:SYD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;OICIIO;GA;;;BU)"))


def test_guard_requires_elevation(monkeypatch) -> None:
    from pathlib import Path

    from src.updates.security import DirectoryGuard

    monkeypatch.setattr("src.updates.security.is_elevated", lambda: False)

    with pytest.raises(UpdateSecurityError):
        with DirectoryGuard(Path("C:/Test")):
            pass


def test_chain_requires_elevation(monkeypatch) -> None:
    from pathlib import Path

    from src.updates.security import DirectoryChainGuard

    monkeypatch.setattr("src.updates.security.is_elevated", lambda: False)

    with pytest.raises(UpdateSecurityError):
        with DirectoryChainGuard(Path("C:/Test")):
            pass


def test_guard_close_is_idempotent() -> None:
    from pathlib import Path
    from unittest.mock import Mock

    from src.updates.security import DirectoryGuard

    guard = DirectoryGuard(Path("C:/Test"))
    handle = Mock()
    guard._handle = handle

    guard.close()
    guard.close()

    handle.Close.assert_called_once()
    assert guard._handle is None


def test_chain_releases_handles_in_reverse_order() -> None:
    from pathlib import Path
    from unittest.mock import Mock

    from src.updates.security import DirectoryChainGuard

    chain = DirectoryChainGuard(Path("C:/Test"))
    manager = Mock()

    chain._handles = [manager.first, manager.second]
    chain.close()
    chain.close()

    assert manager.method_calls == [
        __import__("unittest.mock", fromlist=["call"]).call.second.Close(),
        __import__("unittest.mock", fromlist=["call"]).call.first.Close(),
    ]
    assert not chain._handles


@pytest.mark.parametrize("allow_write_sharing", [False, True])
def test_ensure_relative_directory_creates(monkeypatch, allow_write_sharing: bool) -> None:
    from unittest.mock import Mock

    from src.updates import native_fs, security

    create = Mock(return_value=123)
    validate = Mock()

    monkeypatch.setattr(security, "require_elevation", Mock())
    monkeypatch.setattr(native_fs, "create_relative_directory", create)
    monkeypatch.setattr(security, "validate_directory_handle", validate)

    assert (
        security.ensure_relative_directory(100, "updates", allow_write_sharing=allow_write_sharing)
        == 123
    )

    create.assert_called_once_with(
        100, "updates", security.SECURITY_SDDL, allow_write_sharing=allow_write_sharing
    )
    validate.assert_called_once_with(123, allow_users_execute=False)


@pytest.mark.parametrize("error_code", [80, 183])
@pytest.mark.parametrize("allow_write_sharing", [False, True])
def test_ensure_relative_directory_existing(
    monkeypatch, error_code: int, allow_write_sharing: bool
) -> None:
    import ctypes
    from unittest.mock import Mock

    from src.updates import native_fs, security

    create = Mock(side_effect=ctypes.WinError(error_code))
    open_directory = Mock(return_value=123)
    validate = Mock()

    monkeypatch.setattr(security, "require_elevation", Mock())
    monkeypatch.setattr(native_fs, "create_relative_directory", create)
    monkeypatch.setattr(native_fs, "open_relative_directory", open_directory)
    monkeypatch.setattr(security, "validate_directory_handle", validate)

    assert (
        security.ensure_relative_directory(100, "updates", allow_write_sharing=allow_write_sharing)
        == 123
    )

    open_directory.assert_called_once_with(100, "updates", allow_write_sharing=allow_write_sharing)
    validate.assert_called_once_with(123, allow_users_execute=False)


@pytest.mark.parametrize("error_code", [5, 4395])
def test_ensure_relative_directory_rejects_error(monkeypatch, error_code: int) -> None:
    import ctypes
    from unittest.mock import Mock

    from src.updates import native_fs, security

    create = Mock(side_effect=ctypes.WinError(error_code))
    open_directory = Mock()

    monkeypatch.setattr(security, "require_elevation", Mock())
    monkeypatch.setattr(native_fs, "create_relative_directory", create)
    monkeypatch.setattr(native_fs, "open_relative_directory", open_directory)

    with pytest.raises(OSError) as error:
        security.ensure_relative_directory(100, "updates")

    assert error.value.winerror == error_code
    open_directory.assert_not_called()


def test_ensure_relative_directory_closes_invalid_handle(monkeypatch) -> None:
    from unittest.mock import Mock

    from src.updates import native_fs, security

    close = Mock()
    validate = Mock(side_effect=UpdateSecurityError("Unsafe ACL"))

    monkeypatch.setattr(security, "require_elevation", Mock())
    monkeypatch.setattr(native_fs, "create_relative_directory", Mock(return_value=123))
    monkeypatch.setattr(native_fs, "close_native_handle", close)
    monkeypatch.setattr(security, "validate_directory_handle", validate)

    with pytest.raises(UpdateSecurityError):
        security.ensure_relative_directory(100, "updates")

    close.assert_called_once_with(123)
