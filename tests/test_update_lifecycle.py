import pytest

from src.updates.lifecycle import validate_update_name
from src.updates.security import UpdateSecurityError


def test_valid_update_name():
    prefix = "update-" + "a" * 32

    assert validate_update_name(prefix + ".part") == prefix


@pytest.mark.parametrize(
    "name",
    [
        "",
        "AutoPress.exe",
        "../update.part",
        "update-123.part",
        "update-" + "a" * 32 + ".exe",
        "update-" + "a" * 32 + ".part:stream",
        "update-" + "a" * 32 + ".part ",
        "update-" + "g" * 32 + ".part",
        "C:\\Windows\\test.part",
    ],
)
def test_invalid_update_name(name):
    with pytest.raises(UpdateSecurityError):
        validate_update_name(name)
