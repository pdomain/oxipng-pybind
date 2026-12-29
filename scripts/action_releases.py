"""Look up the latest managed GitHub Action and Rust toolchain releases."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from scripts.commands import run_captured

if TYPE_CHECKING:
    import subprocess

ROOT = Path(__file__).resolve().parents[1]

MANAGED_ACTIONS = (
    "actions/checkout",
    "actions/setup-python",
    "astral-sh/setup-uv",
    "taiki-e/install-action",
    "actions/upload-artifact",
    "actions/download-artifact",
    "peter-evans/create-pull-request",
    "PyO3/maturin-action",
    "pypa/gh-action-pypi-publish",
)
MANAGED_RUST_TOOLCHAIN = "dtolnay/rust-toolchain"


@dataclass(frozen=True)
class ActionRelease:
    """Latest release tag and immutable commit SHA."""

    tag: str
    sha: str


GhRunner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


def run_gh(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a GitHub CLI command and return captured output."""
    return run_captured(command, cwd=ROOT, check=True)


def gh_json(endpoint: str, *, runner: GhRunner = run_gh) -> dict[str, object]:
    """Fetch a GitHub API endpoint as JSON."""
    result = runner(["gh", "api", endpoint])
    return cast("dict[str, object]", json.loads(result.stdout))


def latest_release(action: str, *, runner: GhRunner = run_gh) -> ActionRelease:
    """Return the latest release tag and target commit SHA for an action."""
    release = gh_json(f"repos/{action}/releases/latest", runner=runner)
    tag = release.get("tag_name")
    if not isinstance(tag, str):
        raise TypeError(f"latest release for {action} did not include tag_name")
    tag_ref = gh_json(f"repos/{action}/git/ref/tags/{tag}", runner=runner)
    raw_object = tag_ref.get("object")
    if not isinstance(raw_object, dict):
        raise TypeError(f"tag ref for {action}@{tag} did not include object")
    tag_object = cast("dict[str, object]", raw_object)
    sha = tag_object.get("sha")
    if tag_object.get("type") == "tag" and isinstance(sha, str):
        tag_payload = gh_json(f"repos/{action}/git/tags/{sha}", runner=runner)
        nested_object = tag_payload.get("object")
        if not isinstance(nested_object, dict):
            raise TypeError(f"annotated tag for {action}@{tag} did not include object")
        sha = cast("dict[str, object]", nested_object).get("sha")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise TypeError(f"tag ref for {action}@{tag} did not resolve to a commit SHA")
    return ActionRelease(tag=tag, sha=sha)


def gh_json_list(endpoint: str, *, runner: GhRunner = run_gh) -> list[dict[str, object]]:
    """Fetch every page of a GitHub API list endpoint as one list of objects."""
    result = runner(["gh", "api", "--paginate", "--slurp", endpoint])
    pages: object = json.loads(result.stdout)
    if not isinstance(pages, list):
        raise TypeError(f"{endpoint} did not return a JSON list of pages")
    items: list[dict[str, object]] = []
    for page in cast("list[object]", pages):
        if not isinstance(page, list):
            raise TypeError(f"{endpoint} did not return a JSON list")
        items.extend(
            cast("dict[str, object]", item)
            for item in cast("list[object]", page)
            if isinstance(item, dict)
        )
    return items


def _version_key(version: str) -> tuple[int, ...]:
    """Return a numeric sort key for a dotted version string."""
    return tuple(int(part) for part in version.split("."))


def latest_stable_rust_release(*, runner: GhRunner = run_gh) -> str:
    """Return latest stable Rust version from rust-lang/rust releases."""
    release = gh_json("repos/rust-lang/rust/releases/latest", runner=runner)
    tag = release.get("tag_name")
    if not isinstance(tag, str):
        raise TypeError("latest rust release did not include tag_name")
    version = tag.removeprefix("stable/")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"unexpected stable Rust release tag: {tag}")
    return version


def rust_toolchain_action_versions(major: str, *, runner: GhRunner = run_gh) -> set[str]:
    """Return exact ``X.Y.Z`` versions that exist as refs in the Rust toolchain action.

    Checks both branches and tags, since ``uses: owner/repo@ref`` accepts either.
    """
    versions: set[str] = set()
    for kind in ("heads", "tags"):
        refs = gh_json_list(
            f"repos/{MANAGED_RUST_TOOLCHAIN}/git/matching-refs/{kind}/{major}.", runner=runner
        )
        for ref in refs:
            name = ref.get("ref")
            if not isinstance(name, str):
                continue
            version = name.removeprefix(f"refs/{kind}/")
            if re.fullmatch(r"\d+\.\d+\.\d+", version):
                versions.add(version)
    return versions


def latest_stable_rust_toolchain(*, runner: GhRunner = run_gh) -> str:
    """Return the newest Rust toolchain action ref not newer than stable Rust.

    The action has one ref per Rust version, but it can lag behind a new patch
    release and it pre-creates refs for future minor releases. So the result is
    the stable version when the action has a ref for it, otherwise the newest
    exact version ref below it.
    """
    stable = latest_stable_rust_release(runner=runner)
    major = stable.split(".", 1)[0]
    available = [
        version
        for version in rust_toolchain_action_versions(major, runner=runner)
        if _version_key(version) <= _version_key(stable)
    ]
    if not available:
        raise ValueError(f"{MANAGED_RUST_TOOLCHAIN} has no exact version ref at or below {stable}")
    return max(available, key=_version_key)


def compute_managed_state(*, runner: GhRunner = run_gh) -> tuple[dict[str, ActionRelease], str]:
    """Fetch the latest managed action releases and Rust toolchain version."""
    releases = {action: latest_release(action, runner=runner) for action in MANAGED_ACTIONS}
    rust_toolchain = latest_stable_rust_toolchain(runner=runner)
    return releases, rust_toolchain
