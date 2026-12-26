import json
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request

from src.updates.models import ReleaseAsset, ReleaseInfo
from src.updates.transport import open_request
from src.updates.versioning import is_newer, parse_version

REPOSITORY = "Dilichan/AutoPress"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases"
API_URL = f"{RELEASES_API}/latest"
DOWNLOAD_URL = f"https://github.com/{REPOSITORY}/releases/download"

TIMEOUT = 10
MAX_RESPONSE_SIZE = 2 * 1024 * 1024
MAX_EXECUTABLE_SIZE = 200 * 1024 * 1024


def parse_release(
    payload: dict,
    current_version: str | None,
) -> ReleaseInfo | None:
    if payload.get("draft") is not False:
        return None

    if payload.get("prerelease") is not False:
        return None

    tag = payload["tag_name"]

    if not isinstance(tag, str):
        raise ValueError("Invalid release tag")

    version = ".".join(str(part) for part in parse_version(tag))

    if current_version is not None and not is_newer(version, current_version):
        return None

    assets: dict[str, ReleaseAsset] = {}

    for item in payload["assets"]:
        name = item["name"]

        if name not in ("AutoPress.exe", "update.json", "update.sig"):
            continue

        if name in assets:
            raise ValueError("Duplicate release asset")

        url = item["browser_download_url"]
        size = item["size"]

        expected_url = f"{DOWNLOAD_URL}/{quote(tag, safe='')}/{name}"

        if url != expected_url:
            raise ValueError("Unexpected download URL")

        limit = MAX_EXECUTABLE_SIZE if name == "AutoPress.exe" else 64 * 1024

        if type(size) is not int or not 0 < size <= limit:
            raise ValueError("Invalid asset size")

        if name == "update.sig" and size != 64:
            raise ValueError("Invalid Ed25519 signature size")

        assets[name] = ReleaseAsset(name, url, size)

    if not all(name in assets for name in ("AutoPress.exe", "update.json", "update.sig")):
        return None

    return ReleaseInfo(
        version=version,
        title=str(payload.get("name") or version),
        notes=str(payload.get("body") or ""),
        executable=assets["AutoPress.exe"],
        manifest=assets["update.json"],
        signature=assets["update.sig"],
    )


class GitHubClient:
    def check(self, current_version: str) -> ReleaseInfo | None:
        payload = self._fetch(API_URL, current_version)
        return parse_release(payload, current_version) if payload is not None else None

    def get_installation_release(self, version: str) -> ReleaseInfo:
        stable_version = ".".join(map(str, parse_version(version)))
        url = f"{RELEASES_API}/tags/v{stable_version}"
        payload = self._fetch(url, stable_version)
        release = parse_release(payload, None) if payload is not None else None
        if release is None or release.version != stable_version:
            raise ValueError("The signed stable release for this version is unavailable")
        return release

    def _fetch(self, url: str, current_version: str) -> dict | None:
        request = Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"AutoPress/{current_version}",
            },
        )

        try:
            with open_request(request, timeout=TIMEOUT) as response:
                data = response.read(MAX_RESPONSE_SIZE + 1)
        except HTTPError as error:
            if error.code == 404:
                return None
            raise

        if len(data) > MAX_RESPONSE_SIZE:
            raise ValueError("GitHub response is too large")

        payload = json.loads(data)

        if not isinstance(payload, dict):
            raise ValueError("Invalid GitHub response")

        return payload
