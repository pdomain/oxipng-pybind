#!/usr/bin/env python3
"""Refresh reviewed GitHub Actions refs in workflow files."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.action_releases import MANAGED_RUST_TOOLCHAIN, compute_managed_state, run_gh

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from scripts.action_releases import ActionRelease, GhRunner

ROOT = Path(__file__).resolve().parents[1]

WORKFLOW_DIR = ROOT / ".github/workflows"
HELPERS_PATH = ROOT / "tests" / "helpers" / "workflows.py"
JUSTFILE_PATH = ROOT / "justfile"


@dataclass(frozen=True)
class ReviewedAllowlist:
    """Parsed reviewed action refs and Rust toolchain version from the helpers file."""

    action_refs: dict[str, str]
    rust_toolchain: str


def update_workflow_refs(
    path: Path, *, releases: Mapping[str, ActionRelease], rust_toolchain: str
) -> bool:
    """Update managed action refs in one workflow file."""
    text = path.read_text(encoding="utf-8")
    updated = text
    for action, release in releases.items():
        updated = re.sub(
            rf"(?m)(uses:\s+{re.escape(action)}@)[^\s]+",
            rf"\g<1>{release.sha}",
            updated,
        )
    updated = re.sub(
        rf"(?m)(uses:\s+{re.escape(MANAGED_RUST_TOOLCHAIN)}@)[^\s]+",
        rf"\g<1>{rust_toolchain}",
        updated,
    )
    if updated == text:
        return False
    path.write_text(updated, encoding="utf-8")
    return True


def _bump_workflow_refs(
    workflow_dir: Path, *, releases: Mapping[str, ActionRelease], rust_toolchain: str
) -> list[Path]:
    """Bump managed action refs across all workflow files; return changed paths."""
    return [
        path
        for path in sorted(workflow_dir.glob("*.yml"))
        if update_workflow_refs(path, releases=releases, rust_toolchain=rust_toolchain)
    ]


def update_github_actions(
    *,
    workflow_dir: Path = WORKFLOW_DIR,
    runner: GhRunner = run_gh,
) -> list[Path]:
    """Refresh managed action refs and return changed workflow paths."""
    releases, rust_toolchain = compute_managed_state(runner=runner)
    return _bump_workflow_refs(workflow_dir, releases=releases, rust_toolchain=rust_toolchain)


def _find_action_refs_block(text: str) -> re.Match[str]:
    """Locate the REVIEWED_ACTION_REFS dict literal within helpers file text."""
    match = re.search(r"REVIEWED_ACTION_REFS = \{.*?\n\}", text, re.DOTALL)
    if match is None:
        raise ValueError("REVIEWED_ACTION_REFS block not found in helpers file")
    return match


def parse_reviewed_allowlist(text: str) -> ReviewedAllowlist:
    """Parse the current reviewed action refs and Rust toolchain version from helpers text."""
    block = _find_action_refs_block(text)
    action_refs = dict(re.findall(r'"([^"]+)":\s*"([^"]+)",?', block.group()))
    version_match = re.search(r'RUST_TOOLCHAIN_VERSION = "([^"]+)"', text)
    if version_match is None:
        raise ValueError("RUST_TOOLCHAIN_VERSION not found in helpers file")
    return ReviewedAllowlist(action_refs=action_refs, rust_toolchain=version_match.group(1))


def render_action_refs_block(action_refs: Mapping[str, str]) -> str:
    """Render the REVIEWED_ACTION_REFS dict literal, preserving mapping order."""
    entries = "\n".join(f'    "{action}": "{sha}",' for action, sha in action_refs.items())
    return f"REVIEWED_ACTION_REFS = {{\n{entries}\n}}"


def _ordered_action_names(
    old_refs: Mapping[str, str], releases: Mapping[str, ActionRelease]
) -> list[str]:
    """Order action names as the allowlist's existing keys, then any newly managed actions."""
    ordered = list(old_refs)
    ordered.extend(action for action in releases if action not in old_refs)
    return ordered


def build_new_action_refs(
    *, old_refs: Mapping[str, str], releases: Mapping[str, ActionRelease]
) -> dict[str, str]:
    """Merge latest release SHAs into the allowlist, preserving the existing key order."""
    return {
        action: releases[action].sha if action in releases else old_refs[action]
        for action in _ordered_action_names(old_refs, releases)
    }


def sync_reviewed_refs(
    path: Path, *, releases: Mapping[str, ActionRelease], rust_toolchain: str
) -> bool:
    """Rewrite the reviewed action refs allowlist file in place.

    Returns whether the file's contents changed.
    """
    text = path.read_text(encoding="utf-8")
    old_refs = parse_reviewed_allowlist(text).action_refs
    new_refs = build_new_action_refs(old_refs=old_refs, releases=releases)
    block = _find_action_refs_block(text)
    updated = text[: block.start()] + render_action_refs_block(new_refs) + text[block.end() :]
    updated = re.sub(
        r'RUST_TOOLCHAIN_VERSION = "[^"]+"',
        f'RUST_TOOLCHAIN_VERSION = "{rust_toolchain}"',
        updated,
    )
    if updated == text:
        return False
    path.write_text(updated, encoding="utf-8")
    return True


def sync_justfile_rust_version(path: Path, *, rust_toolchain: str) -> bool:
    """Rewrite the justfile ``RUST_VERSION`` bootstrap pin in place.

    Keeps the local bootstrap toolchain aligned with the reviewed CI version so
    ``test_bootstrap_rust_version_matches_ci_toolchain`` stays green. Returns
    whether the file's contents changed.
    """
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'(?m)^RUST_VERSION := "[^"]+"$',
        f'RUST_VERSION := "{rust_toolchain}"',
        text,
    )
    if count == 0:
        raise ValueError("RUST_VERSION assignment not found in justfile")
    if updated == text:
        return False
    path.write_text(updated, encoding="utf-8")
    return True


def _rendered_action_entry(action: str, release: ActionRelease, old_sha: str | None) -> list[str]:
    """Render review-report lines for one changed action ref."""
    old_short = old_sha[:8] if old_sha is not None else "(new)"
    return [
        f"  {action}",
        f"    repo:      https://github.com/{action}",
        f"    version:   {release.tag}",
        f"    sha:       {old_short} -> {release.sha[:8]}",
        f"    changelog: https://github.com/{action}/releases/tag/{release.tag}",
    ]


def _rendered_rust_entry(old_rust: str, new_rust: str) -> list[str]:
    """Render review-report lines for the Rust toolchain version bump."""
    return [
        f"  {MANAGED_RUST_TOOLCHAIN}",
        "    repo:      https://github.com/rust-lang/rust",
        f"    version:   {old_rust} -> {new_rust}",
        f"    changelog: https://github.com/rust-lang/rust/releases/tag/{new_rust}",
    ]


def render_review_report(
    *,
    old_refs: Mapping[str, str],
    releases: Mapping[str, ActionRelease],
    old_rust: str,
    new_rust: str,
    changed_paths: Sequence[str],
) -> str:
    """Render the human-reviewable report of reviewed action ref changes."""
    ordered_actions = _ordered_action_names(old_refs, releases)
    entries = [
        _rendered_action_entry(action, releases[action], old_refs.get(action))
        for action in ordered_actions
        if action in releases and old_refs.get(action) != releases[action].sha
    ]
    if new_rust != old_rust:
        entries.append(_rendered_rust_entry(old_rust, new_rust))

    if not entries and not changed_paths:
        return "GitHub Action pins already match the latest reviewed releases."

    lines = ["Reviewed GitHub Action pin updates:"]
    for entry in entries:
        lines.append("")
        lines.extend(entry)
    if changed_paths:
        lines.append("")
        lines.append("Updated files:")
        lines.extend(f"  {path}" for path in changed_paths)
    return "\n".join(lines)


def sync_github_actions(
    *,
    workflow_dir: Path = WORKFLOW_DIR,
    helpers_path: Path = HELPERS_PATH,
    justfile_path: Path = JUSTFILE_PATH,
    runner: GhRunner = run_gh,
) -> str:
    """Bump workflow refs, sync the reviewed allowlist, and return the review report."""
    releases, rust_toolchain = compute_managed_state(runner=runner)
    changed_workflows = _bump_workflow_refs(
        workflow_dir, releases=releases, rust_toolchain=rust_toolchain
    )
    old_allowlist = parse_reviewed_allowlist(helpers_path.read_text(encoding="utf-8"))
    allowlist_changed = sync_reviewed_refs(
        helpers_path, releases=releases, rust_toolchain=rust_toolchain
    )
    justfile_changed = sync_justfile_rust_version(justfile_path, rust_toolchain=rust_toolchain)
    changed_paths = [str(path.relative_to(ROOT)) for path in changed_workflows]
    if allowlist_changed:
        changed_paths.append(str(helpers_path.relative_to(ROOT)))
    if justfile_changed:
        changed_paths.append(str(justfile_path.relative_to(ROOT)))
    return render_review_report(
        old_refs=old_allowlist.action_refs,
        releases=releases,
        old_rust=old_allowlist.rust_toolchain,
        new_rust=rust_toolchain,
        changed_paths=sorted(changed_paths),
    )


def main() -> int:
    """Run the GitHub Actions ref refresh."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sync-reviewed-refs",
        action="store_true",
        help="also rewrite the reviewed action refs allowlist and print a review report",
    )
    args = parser.parse_args()
    if args.sync_reviewed_refs:
        print(sync_github_actions())
        return 0
    for path in update_github_actions():
        print(path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
