from unittest.mock import patch

import pytest

from src.updates.native_fs import rename_relative_file


@pytest.mark.parametrize(
    "name",
    ["", ".", "..", "../AutoPress.exe", "CON", "test:stream"],
)
def test_rename_rejects_invalid_name(name):
    with pytest.raises(ValueError):
        rename_relative_file(1, 2, name)


@pytest.mark.parametrize("handle,parent", [(0, 1), (1, 0)])
def test_rename_rejects_invalid_handles(handle, parent):
    with pytest.raises(ValueError):
        rename_relative_file(handle, parent, "test.part")


def test_rename_calls_windows_api():
    with patch(
        "src.updates.native_fs.NtSetInformationFile",
        return_value=0,
    ) as native:
        rename_relative_file(1, 2, "test.part")

    native.assert_called_once()
    assert native.call_args.args[0] == 1
    assert native.call_args.args[4] == 10


def test_rename_reports_windows_failure():
    with (
        patch(
            "src.updates.native_fs.NtSetInformationFile",
            return_value=-1073741811,
        ),
        pytest.raises(OSError),
    ):
        rename_relative_file(1, 2, "test.part")
