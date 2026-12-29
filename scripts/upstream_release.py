"""Look up upstream oxipng releases on GitHub and crates.io."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, cast

HTTP_NOT_FOUND = 404
GITHUB_API_VERSION = "2022-11-28"
GITHUB_USER_AGENT = "oxipng-pybind-bump"
UPSTREAM_VERSION_PATTERN = re.compile(r"^v?(?P<version>\d+\.\d+\.\d+)$")


def normalize_version(version: str) -> str:
    """Normalize GitHub tag names to packaging versions."""
    match = UPSTREAM_VERSION_PATTERN.fullmatch(version)
    if match is None:
        raise ValueError(f"unsupported upstream version: {version}")
    return match.group("version")


def _github_request_headers(token: str | None) -> dict[str, str]:
    """Build request headers for the GitHub REST API, authenticating if able."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
        "User-Agent": GITHUB_USER_AGENT,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def latest_upstream_version() -> str:
    """Fetch the latest upstream oxipng release version.

    Authenticates with ``GITHUB_TOKEN`` (or ``GH_TOKEN``) when present so that
    scheduled CI runs use GitHub's 5000/hr authenticated rate limit instead of
    the 60/hr unauthenticated limit shared across GitHub-hosted runner egress
    IPs. Local runs without a token still work unauthenticated.
    """
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = _github_request_headers(token)
    with urllib.request.urlopen(
        urllib.request.Request(
            "https://api.github.com/repos/oxipng/oxipng/releases/latest", headers=headers
        ),
        timeout=30,
    ) as response:
        raw_payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(raw_payload, dict):
        raise TypeError("GitHub release payload must be a JSON object")
    payload = cast("dict[str, object]", raw_payload)
    try:
        tag_name = payload["tag_name"]
    except KeyError as error:
        raise RuntimeError("GitHub release payload is missing tag_name") from error
    if not isinstance(tag_name, str):
        raise TypeError("GitHub release payload tag_name must be a string")
    return normalize_version(tag_name)


def crates_io_version_available(version: str) -> bool:
    """Return whether crates.io has indexed the target oxipng crate version."""
    try:
        with urllib.request.urlopen(
            f"https://crates.io/api/v1/crates/oxipng/{version}", timeout=30
        ) as response:
            payload = cast("dict[str, Any]", json.loads(response.read().decode("utf-8")))
    except urllib.error.HTTPError as error:
        # HTTPError is a file-like response object (urllib wraps it in a
        # tempfile-backed closer). Close it so its finalizer does not emit a
        # spurious ResourceWarning on garbage collection.
        with error:
            if error.code == HTTP_NOT_FOUND:
                return False
            raise
    crate_version = payload.get("version")
    if not isinstance(crate_version, dict):
        return False
    crate_version_data = cast("dict[str, object]", crate_version)
    return crate_version_data.get("num") == version
