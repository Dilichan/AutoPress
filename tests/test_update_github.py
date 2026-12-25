import json
from email.message import Message
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

import pytest

from src.updates.github_client import (
    DOWNLOAD_URL,
    MAX_EXECUTABLE_SIZE,
    GitHubClient,
    parse_release,
)


def make_release(tag="v0.4.0"):
    return {
        "tag_name": tag,
        "name": "AutoPress",
        "body": "Release notes",
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": name,
                "browser_download_url": f"{DOWNLOAD_URL}/{tag}/{name}",
                "size": size,
            }
            for name, size in (
                ("AutoPress.exe", 45000000),
                ("update.json", 256),
                ("update.sig", 64),
            )
        ],
    }


def test_new_release():
    result = parse_release(make_release(), "0.3.0")

    assert result is not None
    assert result.version == "0.4.0"
    assert result.executable.name == "AutoPress.exe"
    assert result.manifest.name == "update.json"
    assert result.signature.name == "update.sig"


@pytest.mark.parametrize("tag", ["v0.3.0", "v0.2.0"])
def test_no_new_version(tag):
    assert parse_release(make_release(tag), "0.3.0") is None


@pytest.mark.parametrize("field", ["draft", "prerelease"])
def test_unpublished_release(field):
    payload = make_release()
    payload[field] = True

    assert parse_release(payload, "0.3.0") is None


@pytest.mark.parametrize(
    "name",
    ["AutoPress.exe", "update.json", "update.sig"],
)
def test_missing_asset(name):
    payload = make_release()
    payload["assets"] = [item for item in payload["assets"] if item["name"] != name]

    assert parse_release(payload, "0.3.0") is None


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/Dilichan/AutoPress/AutoPress.exe",
        "https://example.com/AutoPress.exe",
        "https://github.com/OtherUser/AutoPress/AutoPress.exe",
    ],
)
def test_invalid_download_url(url):
    payload = make_release()
    payload["assets"][0]["browser_download_url"] = url

    with pytest.raises(ValueError):
        parse_release(payload, "0.3.0")


@pytest.mark.parametrize(
    "size",
    [0, -1, MAX_EXECUTABLE_SIZE + 1, True, "1000"],
)
def test_invalid_asset_size(size):
    payload = make_release()
    payload["assets"][0]["size"] = size

    with pytest.raises(ValueError):
        parse_release(payload, "0.3.0")


def test_duplicate_asset():
    payload = make_release()
    payload["assets"].append(payload["assets"][0])

    with pytest.raises(ValueError):
        parse_release(payload, "0.3.0")


def test_client_success():
    response = BytesIO(json.dumps(make_release()).encode())

    with patch(
        "src.updates.github_client.open_request",
        return_value=response,
    ):
        result = GitHubClient().check("0.3.0")

    assert result is not None
    assert result.version == "0.4.0"


def test_client_no_releases():
    error = HTTPError(
        "https://api.github.com",
        404,
        "Not Found",
        Message(),
        None,
    )

    with patch(
        "src.updates.github_client.open_request",
        side_effect=error,
    ):
        assert GitHubClient().check("0.3.0") is None


def test_client_rate_limit():
    error = HTTPError(
        "https://api.github.com",
        403,
        "Rate Limit",
        Message(),
        None,
    )

    with (
        patch(
            "src.updates.github_client.open_request",
            side_effect=error,
        ),
        pytest.raises(HTTPError),
    ):
        GitHubClient().check("0.3.0")


def test_client_invalid_json():
    with (
        patch(
            "src.updates.github_client.open_request",
            return_value=BytesIO(b"invalid json"),
        ),
        pytest.raises(ValueError),
    ):
        GitHubClient().check("0.3.0")


@pytest.mark.parametrize("size", [1, 63, 65, 1024])
def test_invalid_signature_size(size):
    payload = make_release()

    for asset in payload["assets"]:
        if asset["name"] == "update.sig":
            asset["size"] = size

    with pytest.raises(ValueError):
        parse_release(payload, "0.3.0")
