"""Background-friendly GitHub Releases update checks."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

LATEST_RELEASE_API = "https://api.github.com/repos/michaelkage/NETWATCH/releases/latest"
VERSION_PATTERN = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


@dataclass(frozen=True)
class UpdateCheckResult:
    status: str
    current_version: str
    latest_version: str | None = None
    release_url: str | None = None
    message: str = ""


def _version_key(value: str) -> tuple[int, int, int] | None:
    match = VERSION_PATTERN.fullmatch(value.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.groups())


def check_for_update(current_version: str, timeout: float = 5.0) -> UpdateCheckResult:
    """Check the latest stable GitHub Release without blocking the caller."""
    request = Request(
        LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "NETWATCH-update-checker",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            release = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 404:
            return UpdateCheckResult(
                "unreleased", current_version,
                message="No stable NETWATCH release has been published yet.",
            )
        return UpdateCheckResult(
            "error", current_version, message=f"Update check failed (HTTP {exc.code})."
        )
    except (URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError) as exc:
        return UpdateCheckResult(
            "error", current_version, message=f"Could not check for updates: {exc}"
        )

    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return UpdateCheckResult(
            "error", current_version, message="GitHub returned an invalid stable release response."
        )

    tag = release.get("tag_name")
    release_url = release.get("html_url")
    latest_key = _version_key(tag) if isinstance(tag, str) else None
    current_key = _version_key(current_version)
    if latest_key is None or current_key is None or not isinstance(release_url, str):
        return UpdateCheckResult(
            "error", current_version, message="The release version could not be interpreted."
        )

    if latest_key > current_key:
        return UpdateCheckResult(
            "available", current_version, tag.lstrip("v"), release_url,
            message="A newer stable version is available.",
        )
    return UpdateCheckResult(
        "current", current_version, tag.lstrip("v"), release_url,
        message="NETWATCH is up to date.",
    )
