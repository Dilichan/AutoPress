import pytest

from src.updates.recovery import STAGED_FILE


@pytest.mark.parametrize("suffix", ["part", "json", "sig"])
def test_valid_staged_filename(suffix):
    prefix = "update-" + "a" * 32
    match = STAGED_FILE.fullmatch(prefix + "." + suffix)

    assert match is not None
    assert match.group(1) == prefix


@pytest.mark.parametrize(
    "name",
    [
        "AutoPress.exe",
        "settings.json",
        "application.log",
        "test.bin",
        "update-123.part",
        "../update.part",
        "update-" + "a" * 32 + ".exe",
        "update-" + "a" * 32 + ".part:stream",
        "update-" + "a" * 32 + ".part ",
    ],
)
def test_invalid_staged_filename(name):
    assert STAGED_FILE.fullmatch(name) is None
