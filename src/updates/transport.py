from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ALLOWED_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
    }
)

TIMEOUT = 15


def validate_url(url: str) -> None:
    if any(ord(char) <= 32 or ord(char) == 127 for char in url):
        raise ValueError("Invalid characters in update URL")

    parsed = urlsplit(url)

    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
        or parsed.fragment
        or "\\" in parsed.netloc
    ):
        raise ValueError("Untrusted update URL")


class SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)

        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_request(request: Request, timeout: float = TIMEOUT):
    validate_url(request.full_url)

    opener = build_opener(SafeRedirectHandler())

    response = opener.open(request, timeout=timeout)

    try:
        validate_url(response.geturl())
    except Exception:
        response.close()
        raise

    return response


def open_download(url: str):
    request = Request(
        url,
        headers={
            "User-Agent": "AutoPress-Updater",
            "Accept": "application/octet-stream",
            "Accept-Encoding": "identity",
        },
    )

    return open_request(request)
