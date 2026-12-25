import pytest
import win32security

from src.updates.install_target import validate_install_descriptor
from src.updates.security import UpdateSecurityError


def descriptor(sddl):
    return win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        sddl,
        win32security.SDDL_REVISION_1,
    )


def test_trusted_install_permissions():
    value = descriptor("O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FRFX;;;BU)")

    validate_install_descriptor(value)


@pytest.mark.parametrize(
    "permissions",
    [
        "FA",
        "FW",
        "GW",
        "0x00000002",
        "0x00000004",
        "0x00000010",
        "0x00000100",
        "0x00010000",
        "0x00040000",
        "0x00080000",
    ],
)
def test_reject_untrusted_write_permissions(permissions):
    value = descriptor(f"O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;{permissions};;;BU)")

    with pytest.raises(UpdateSecurityError):
        validate_install_descriptor(value)


def test_reject_untrusted_owner():
    value = descriptor("O:BUG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)")

    with pytest.raises(UpdateSecurityError):
        validate_install_descriptor(value)
