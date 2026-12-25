import hashlib
from io import BytesIO

import pytest

from src.updates.file_copy import (
    MAX_FILE_SIZE,
    FileDigest,
    calculate_digest,
    copy_verified,
)


def test_calculate_digest():
    data = b"AutoPress executable"

    result = calculate_digest(BytesIO(data))

    assert result.size == len(data)
    assert result.sha256 == hashlib.sha256(data).hexdigest()


def test_empty_file_rejected():
    with pytest.raises(ValueError):
        calculate_digest(BytesIO())


def test_copy_verified(tmp_path):
    source = BytesIO(b"AutoPress executable")
    expected = calculate_digest(source)

    with (tmp_path / "backup.bin").open("w+b") as destination:
        assert copy_verified(source, destination, expected) == expected
        assert destination.read() == b"AutoPress executable"


@pytest.mark.parametrize("size", [0, -1, MAX_FILE_SIZE + 1])
def test_invalid_expected_size(tmp_path, size):
    expected = FileDigest(size, "0" * 64)

    with (tmp_path / "backup.bin").open("w+b") as destination:
        with pytest.raises(ValueError):
            copy_verified(BytesIO(b"test"), destination, expected)


@pytest.mark.parametrize(
    "data",
    [b"short", b"modified data", b"unexpected longer data"],
)
def test_modified_source_rejected(tmp_path, data):
    expected = calculate_digest(BytesIO(b"original data"))

    with (tmp_path / "backup.bin").open("w+b") as destination:
        with pytest.raises(ValueError):
            copy_verified(BytesIO(data), destination, expected)


def test_copy_replaces_destination_contents(tmp_path):
    source = BytesIO(b"new")
    expected = calculate_digest(source)

    with (tmp_path / "backup.bin").open("w+b") as destination:
        destination.write(b"previous longer contents")
        copy_verified(source, destination, expected)
        assert destination.read() == b"new"
