import pytest

from src.updates.install_files import backup_name, staged_name
from src.updates.security import UpdateSecurityError


def test_backup_name():
    identifier = "a" * 32
    assert backup_name(identifier) == f"backup-{identifier}.exe"


def test_staged_name():
    identifier = "b" * 32
    assert staged_name(identifier) == f"staged-{identifier}.tmp"


@pytest.mark.parametrize("factory", [backup_name, staged_name])
@pytest.mark.parametrize("identifier", ["", "..", "../test", "a" * 31, "g" * 32])
def test_invalid_file_identifier(factory, identifier):
    with pytest.raises(UpdateSecurityError):
        factory(identifier)
