#!/usr/bin/env python3
"""Bump oxipng-pybind to the latest upstream oxipng release."""

from __future__ import annotations

import re
from argparse import ArgumentParser
from pathlib import Path
from typing import TYPE_CHECKING

import tomlkit

from scripts.commands import emit_github_output, run_streamed
from scripts.upstream_release import (
    crates_io_version_available,
    latest_upstream_version,
    normalize_version,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

ROOT = Path(__file__).resolve().parents[1]

WRAPPER_VERSION_PATTERN = re.compile(r"^(?P<base>\d+\.\d+\.\d+)(?:\.post(?P<post>\d+))?$")


def next_post_release(version: str) -> str:
    """Return the next PEP 440 post release for a wrapper version."""
    match = WRAPPER_VERSION_PATTERN.fullmatch(version)
    if match is None:
        raise ValueError(f"unsupported wrapper version: {version}")
    base = match.group("base")
    post = match.group("post")
    if post is None:
        return f"{base}.post1"
    return f"{base}.post{int(post) + 1}"


def read_pyproject_version(path: Path) -> str:
    """Read the Python package version."""
    document = tomlkit.parse(path.read_text(encoding="utf-8"))
    return str(document["project"]["version"])


def update_pyproject_toml(path: Path, version: str) -> None:
    """Update the Python package version."""
    document = tomlkit.parse(path.read_text(encoding="utf-8"))
    document["project"]["version"] = version
    path.write_text(tomlkit.dumps(document), encoding="utf-8")


def read_pinned_upstream_version(path: Path) -> str:
    """Read the pinned upstream oxipng dependency version."""
    document = tomlkit.parse(path.read_text(encoding="utf-8"))
    return str(document["dependencies"]["oxi"]["version"]).lstrip("=")


def update_cargo_toml(path: Path, version: str) -> None:
    """Update the Rust package and upstream dependency versions."""
    document = tomlkit.parse(path.read_text(encoding="utf-8"))
    document["package"]["version"] = version
    document["dependencies"]["oxi"]["version"] = f"={version}"
    path.write_text(tomlkit.dumps(document), encoding="utf-8")


def update_cargo_lock(version: str) -> None:
    """Refresh Cargo.lock for the requested upstream oxipng version."""
    run_streamed(["cargo", "update", "-p", "oxipng", "--precise", version], cwd=ROOT)


def update_uv_lock() -> None:
    """Refresh uv.lock for the updated Python package metadata."""
    run_streamed(["uv", "lock"], cwd=ROOT)


def write_target_version(version: str, path: Path) -> None:
    """Write the target upstream version for workflow steps."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(version + "\n", encoding="utf-8")


def append_upstream_release_note(version: str, *, root: Path = ROOT) -> None:
    """Append the upstream release note entry to CHANGELOG.md for automated bumps."""
    marker = "## Release Notes\n"
    entry = (
        f"\n## {version} - Bump Version\n"
        f"\n- Rebuilt `oxipng-pybind` to track upstream `oxipng` {version}.\n"
    )
    # One open handle, so no separate existence check can go stale before the write.
    try:
        handle = (root / "CHANGELOG.md").open("r+", encoding="utf-8")
    except FileNotFoundError:
        return
    with handle:
        text = handle.read()
        if entry in text:
            return
        if marker in text:
            text = text.replace(marker, marker + entry, 1)
        else:
            text = text.rstrip() + "\n\n" + marker + entry + "\n"
        handle.seek(0)
        handle.write(text)
        handle.truncate()


def bump_upstream_files(
    version: str,
    *,
    pyproject_path: Path = ROOT / "pyproject.toml",
    cargo_path: Path = ROOT / "Cargo.toml",
    target_version_path: Path = ROOT / ".cache/upstream-bump/target-version.txt",
    changelog_root: Path | None = None,
) -> bool:
    """Update tracked files for a new upstream release."""
    current_upstream = read_pinned_upstream_version(cargo_path)
    write_target_version(version, target_version_path)
    if current_upstream == version:
        return False
    update_pyproject_toml(pyproject_path, version)
    update_cargo_toml(cargo_path, version)
    update_cargo_lock(version)
    update_uv_lock()
    appended_version = read_pyproject_version(pyproject_path)
    append_upstream_release_note(appended_version, root=changelog_root or pyproject_path.parent)
    return True


def bump_wrapper_post_release(pyproject_path: Path = ROOT / "pyproject.toml") -> str:
    """Bump the Python package to the next wrapper-only post release."""
    version = next_post_release(read_pyproject_version(pyproject_path))
    update_pyproject_toml(pyproject_path, version)
    update_uv_lock()
    return version


def main(argv: Sequence[str] | None = None) -> int:
    """Run upstream or wrapper-only version bumps."""
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--wrapper-post",
        action="store_true",
        help="bump only the Python package to the next .postN release",
    )
    mode.add_argument(
        "--version",
        type=normalize_version,
        help="bump to this exact upstream version instead of querying the latest release",
    )
    args = parser.parse_args(argv)

    if args.wrapper_post:
        version = bump_wrapper_post_release()
        emit_github_output("wrapper-version", version)
        print(f"updated oxipng-pybind wrapper version to {version}")
        return 0

    version = args.version or latest_upstream_version()
    emit_github_output("target-version", version)
    if not crates_io_version_available(version):
        emit_github_output("upstream-crate-available", "false")
        print(f"oxipng {version} is not available on crates.io yet; retry later.")
        return 0

    changed = bump_upstream_files(version)
    if changed:
        print(f"updated oxipng-pybind to oxipng {version}")
    else:
        print(f"oxipng-pybind already pins oxipng {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
