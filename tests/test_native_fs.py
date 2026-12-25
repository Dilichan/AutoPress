import pytest

from src.updates.native_fs import validate_component


@pytest.mark.parametrize(
    "name",
    [
        "AutoPress.exe",
        "AutoPress.exe.part",
        "update.json",
        "update.sig",
        "updates",
        "backup",
        "updater",
    ],
)
def test_valid_component(name: str) -> None:
    assert validate_component(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        ".",
        "..",
        "../test",
        "..\\test",
        "C:\\Windows",
        "\\Windows",
        "folder/file",
        "folder\\file",
        "file.exe:stream",
        "file\x00.exe",
        "file.",
        "file ",
        "CON",
        "NUL.txt",
        "COM1.exe",
        "LPT9",
        "COM¹",
        "CONIN$",
        "a" * 256,
    ],
)
def test_invalid_component(name: str) -> None:
    with pytest.raises(ValueError):
        validate_component(name)
