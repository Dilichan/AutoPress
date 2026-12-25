from contextlib import contextmanager

import win32event
import win32security

from src.updates.security import UpdateSecurityError, require_elevation

MUTEX_NAME = r"Global\AutoPress.UpdateLifecycle.v1"
HELPER_MUTEX_NAME = r"Global\AutoPress.UpdateHelper.v1"
MUTEX_SDDL = "O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)"


def validate_mutex_security(handle: int) -> None:
    descriptor = win32security.GetSecurityInfo(
        handle,
        win32security.SE_KERNEL_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )

    trusted = {"S-1-5-18", "S-1-5-32-544"}

    owner = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())

    if owner not in trusted:
        raise UpdateSecurityError("Untrusted mutex owner")

    control, _ = descriptor.GetSecurityDescriptorControl()

    if not control & win32security.SE_DACL_PROTECTED:
        raise UpdateSecurityError("Mutex DACL is not protected")

    dacl = descriptor.GetSecurityDescriptorDacl()

    if dacl is None or dacl.GetAceCount() != 2:
        raise UpdateSecurityError("Invalid mutex DACL")

    seen: set[str] = set()

    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)

        if len(ace) != 3:
            raise UpdateSecurityError("Unsupported mutex ACE format")

        header = ace[0]
        mask = ace[1]
        sid = ace[-1]
        ace_type, flags = header
        identity = win32security.ConvertSidToStringSid(sid)

        if ace_type != 0 or flags != 0 or identity not in trusted or mask != 0x001F0001:
            raise UpdateSecurityError("Untrusted mutex ACE")

        seen.add(identity)

    if seen != trusted:
        raise UpdateSecurityError("Incomplete mutex DACL")


@contextmanager
def _named_mutex(name: str, timeout_ms: int = 0):
    require_elevation()

    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        MUTEX_SDDL,
        win32security.SDDL_REVISION_1,
    )

    attributes = win32security.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = descriptor
    attributes.bInheritHandle = False

    handle = win32event.CreateMutex(
        attributes,
        False,
        name,
    )

    acquired = False

    try:
        validate_mutex_security(int(handle))
        result = win32event.WaitForSingleObject(
            int(handle),
            timeout_ms,
        )

        if result == win32event.WAIT_TIMEOUT:
            yield False
            return

        if result not in (
            win32event.WAIT_OBJECT_0,
            0x00000080,
        ):
            raise UpdateSecurityError(f"Unexpected mutex wait result: {result}")

        acquired = True
        yield True

    finally:
        try:
            if acquired:
                win32event.ReleaseMutex(int(handle))
        finally:
            handle.Close()


def update_mutex(timeout_ms: int = 0):
    return _named_mutex(MUTEX_NAME, timeout_ms)


def helper_mutex(timeout_ms: int = 0):
    return _named_mutex(HELPER_MUTEX_NAME, timeout_ms)
