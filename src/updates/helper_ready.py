from collections.abc import Iterator
from contextlib import contextmanager

import pywintypes
import win32api
import win32event
import win32security

from src.updates.event_security import validate_ready_event
from src.updates.security import UpdateSecurityError, require_elevation
from src.updates.transaction_journal import journal_name

EVENT_SDDL = "O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)"


def ready_event_name(transaction_id: str) -> str:
    journal_name(transaction_id)
    return f"Global\\AutoPress.UpdateReady.{transaction_id}"


@contextmanager
def create_ready_event(
    transaction_id: str,
) -> Iterator[int]:
    require_elevation()

    attributes = pywintypes.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = (
        win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(EVENT_SDDL, 1)
    )
    attributes.bInheritHandle = False

    handle = win32event.CreateEvent(
        attributes,
        True,
        False,
        ready_event_name(transaction_id),
    )

    already_exists = win32api.GetLastError() == 183

    try:
        if already_exists:
            raise UpdateSecurityError("Update readiness event already exists")

        validate_ready_event(handle)
        yield handle
    finally:
        win32api.CloseHandle(handle)


def wait_until_ready(
    handle: int,
    timeout_ms: int = 30000,
) -> bool:
    if not 0 < timeout_ms <= 120000:
        raise ValueError("Invalid readiness timeout")

    result = win32event.WaitForSingleObject(handle, timeout_ms)

    if result == win32event.WAIT_OBJECT_0:
        return True

    if result == win32event.WAIT_TIMEOUT:
        return False

    raise OSError(f"Unexpected event wait result: {result}")


def signal_ready(transaction_id: str) -> None:
    require_elevation()

    handle = win32event.OpenEvent(
        0x00020002,
        False,
        ready_event_name(transaction_id),
    )

    try:
        validate_ready_event(handle)
        win32event.SetEvent(handle)
    finally:
        win32api.CloseHandle(handle)


def approval_event_id(transaction_id: str) -> str:
    import hashlib

    journal_name(transaction_id)
    return hashlib.sha256(f"approval:{transaction_id}".encode("ascii")).hexdigest()[:32]


def wait_for_approval(transaction_id: str) -> bool:
    require_elevation()

    handle = win32event.OpenEvent(
        0x00120000,
        False,
        ready_event_name(approval_event_id(transaction_id)),
    )

    try:
        validate_ready_event(handle)
        signal_ready(transaction_id)
        return wait_until_ready(handle, timeout_ms=60000)
    finally:
        win32api.CloseHandle(handle)
