import win32security

from src.updates.security import UpdateSecurityError

EVENT_ALL_ACCESS = 0x1F0003


def validate_ready_event(handle: int) -> None:
    descriptor = win32security.GetSecurityInfo(
        handle,
        win32security.SE_KERNEL_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )

    trusted = {
        "S-1-5-18",
        "S-1-5-32-544",
    }

    owner = descriptor.GetSecurityDescriptorOwner()

    if win32security.ConvertSidToStringSid(owner) not in trusted:
        raise UpdateSecurityError("Untrusted readiness event owner")

    control, _ = descriptor.GetSecurityDescriptorControl()

    if not control & 0x1000:
        raise UpdateSecurityError("Readiness event DACL is not protected")

    dacl = descriptor.GetSecurityDescriptorDacl()

    if dacl is None or dacl.GetAceCount() != 2:
        raise UpdateSecurityError("Invalid readiness event DACL")

    seen: set[str] = set()

    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)
        if len(ace) != 3:
            raise UpdateSecurityError("Unsupported readiness event ACE")
        header = ace[0]
        mask = ace[1]
        sid = ace[-1]
        identity = win32security.ConvertSidToStringSid(sid)

        if header != (0, 0) or mask != EVENT_ALL_ACCESS or identity not in trusted:
            raise UpdateSecurityError("Unsafe readiness event permissions")

        seen.add(identity)

    if seen != trusted:
        raise UpdateSecurityError("Missing trusted readiness event permissions")
