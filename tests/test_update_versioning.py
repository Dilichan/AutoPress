import pytest

from src.updates.versioning import is_newer, parse_version


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.3.0", (0, 3, 0)),
        ("v0.3.0", (0, 3, 0)),
        ("1.10.25", (1, 10, 25)),
        ("10.0.0", (10, 0, 0)),
    ],
)
def test_parse_version(value, expected):
    assert parse_version(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "latest",
        "1.0",
        "1.0.0.0",
        "1.0.0-beta",
        "1.0.0-rc1",
        "-1.0.0",
        "01.0.0",
        "1.00.0",
    ],
)
def test_invalid_version(value):
    with pytest.raises(ValueError):
        parse_version(value)


@pytest.mark.parametrize(
    ("candidate", "current", "expected"),
    [
        ("0.3.1", "0.3.0", True),
        ("0.4.0", "0.3.0", True),
        ("1.0.0", "0.3.0", True),
        ("0.10.0", "0.9.0", True),
        ("0.3.0", "0.3.0", False),
        ("0.2.0", "0.3.0", False),
        ("v0.3.0", "0.3.0", False),
    ],
)
def test_version_comparison(candidate, current, expected):
    assert is_newer(candidate, current) is expected
