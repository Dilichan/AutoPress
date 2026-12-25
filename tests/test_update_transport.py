import pytest

from src.updates.transport import validate_url


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/Dilichan/AutoPress/releases/download/v0.4.0/AutoPress.exe",
        "https://api.github.com/repos/Dilichan/AutoPress/releases/latest",
        "https://release-assets.githubusercontent.com/example",
        "https://objects.githubusercontent.com/example",
        "https://github.com:443/example",
    ],
)
def test_allowed_url(url):
    validate_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/example",
        "https://example.com/AutoPress.exe",
        "https://github.com.example.com/file",
        "https://github.com@example.com/file",
        "https://user:password@github.com/file",
        "https://github.com:8080/file",
        "file:///C:/Windows/test.exe",
        "ftp://github.com/file",
        "https://127.0.0.1/file",
        "https://github.com/file#fragment",
    ],
)
def test_rejected_url(url):
    with pytest.raises(ValueError):
        validate_url(url)


@pytest.mark.parametrize(
    "destination",
    [
        "http://github.com/file",
        "https://example.com/file",
        "https://github.com.example.com/file",
        "file:///C:/Windows/test.exe",
    ],
)
def test_reject_unsafe_redirect(destination):
    from urllib.request import Request

    from src.updates.transport import SafeRedirectHandler

    handler = SafeRedirectHandler()
    request = Request("https://github.com/example")

    with pytest.raises(ValueError):
        handler.redirect_request(request, None, 302, "Found", {}, destination)


def test_allow_github_asset_redirect():
    from urllib.request import Request

    from src.updates.transport import SafeRedirectHandler

    handler = SafeRedirectHandler()
    request = Request("https://github.com/example")
    destination = "https://release-assets.githubusercontent.com/file"

    result = handler.redirect_request(request, None, 302, "Found", {}, destination)

    assert result is not None
    assert result.full_url == destination


def test_open_request_rejects_unsafe_url():
    from unittest.mock import patch
    from urllib.request import Request

    from src.updates.transport import open_request

    with patch("src.updates.transport.build_opener") as builder:
        with pytest.raises(ValueError):
            open_request(Request("https://example.com/file"))

    builder.assert_not_called()


def test_open_request_uses_safe_transport():
    from unittest.mock import Mock, patch
    from urllib.request import Request

    from src.updates.transport import SafeRedirectHandler, open_request

    request = Request("https://api.github.com/example")
    response = Mock()
    response.geturl.return_value = request.full_url

    with patch("src.updates.transport.build_opener") as builder:
        opener = builder.return_value
        opener.open.return_value = response

        assert open_request(request, timeout=10) is response

        opener.open.assert_called_once_with(request, timeout=10)

        assert isinstance(
            builder.call_args.args[0],
            SafeRedirectHandler,
        )


def test_open_request_rejects_unsafe_final_url():
    from unittest.mock import Mock, patch
    from urllib.request import Request

    from src.updates.transport import open_request

    response = Mock()
    response.geturl.return_value = "https://example.com/file"

    with patch("src.updates.transport.build_opener") as builder:
        builder.return_value.open.return_value = response

        with pytest.raises(ValueError):
            open_request(Request("https://github.com/example"))

    response.close.assert_called_once()


@pytest.mark.parametrize(
    "url",
    [
        " https://github.com/file",
        "https://github.com/\nfile",
        "https://github.com/\tfile",
        "https://github.com\\example.com/file",
    ],
)
def test_reject_malformed_url(url):
    with pytest.raises(ValueError):
        validate_url(url)
