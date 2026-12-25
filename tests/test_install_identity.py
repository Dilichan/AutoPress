import pytest
from pydantic import ValidationError

from src.updates.install_identity import InstallIdentity


def test_install_identity():
    identity = InstallIdentity(
        install_path="C:/Program Files/AutoPress/AutoPress.exe",
        volume_serial=123,
        directory_file_id=456,
    )

    assert identity.volume_serial == 123
    assert identity.directory_file_id == 456
    assert InstallIdentity.model_validate_json(identity.model_dump_json()) == identity


@pytest.mark.parametrize(
    "path",
    [
        "AutoPress.exe",
        "C:AutoPress.exe",
        "C:/AutoPress.exe",
        "C:/Apps/../AutoPress.exe",
        "C:/Apps/Other.exe",
        "C:/Apps/AutoPress.exe:stream",
        "//server/share/AutoPress.exe",
    ],
)
def test_invalid_install_path(path):
    with pytest.raises(ValidationError):
        InstallIdentity(
            install_path=path,
            volume_serial=123,
            directory_file_id=456,
        )


@pytest.mark.parametrize(
    "serial,file_id",
    [
        (-1, 1),
        (1, -1),
        (2**32, 1),
        (1, 2**64),
    ],
)
def test_invalid_install_identifier(serial, file_id):
    with pytest.raises(ValidationError):
        InstallIdentity(
            install_path="C:/Apps/AutoPress.exe",
            volume_serial=serial,
            directory_file_id=file_id,
        )
