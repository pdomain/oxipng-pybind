#!/usr/bin/env python3
"""Audit GitHub repository settings used by project automation."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REQUIRED_CHECKS = (
    "pre-commit checks",
    "python tests",
    "rust tests",
    "dependency audit",
    "release file checks",
    "public api py3.10",
    "public api py3.11",
    "public api py3.12",
    "public api py3.13",
    "public api py3.14",
)
DEFAULT_REQUIRED_SECRETS = ("DEPENDENCY_REFRESH_TOKEN", "UPSTREAM_BUMP_TOKEN")
GITHUB_API_HEADERS = (
    "Accept: application/vnd.github+json",
    "X-GitHub-Api-Version: 2022-11-28",
)

# Ruleset rule types that block some change to a branch. Pattern rules only
# constrain names and messages, so they do not count.
PROTECTIVE_RULE_TYPES = frozenset(
    {
        "deletion",
        "merge_queue",
        "non_fast_forward",
        "pull_request",
        "required_linear_history",
        "required_signatures",
        "update",
    }
)

GhRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class AuditLine:
    """One audited setting result."""

    passed: bool
    message: str


def resolve_executable(name: str) -> str:
    """Resolve an executable path for subprocess calls."""
    executable = shutil.which(name)
    if executable is None:
        raise RuntimeError(f"{name} executable not found on PATH")
    return executable


def run_gh(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a GitHub CLI command and return captured output."""
    resolved_command = [resolve_executable(command[0]), *command[1:]]
    return subprocess.run(  # noqa: S603
        resolved_command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )


def gh_api(endpoint: str, runner: GhRunner) -> dict[str, object]:
    """Fetch and decode a GitHub API endpoint that returns an object."""
    return cast("dict[str, object]", gh_api_json(endpoint, runner))


def gh_api_json(endpoint: str, runner: GhRunner) -> object:
    """Fetch and decode a GitHub API endpoint with gh."""
    command = ["gh", "api"]
    for header in GITHUB_API_HEADERS:
        command.extend(["-H", header])
    command.append(endpoint)
    result = runner(command)
    return json.loads(result.stdout)


def current_repo(runner: GhRunner) -> str:
    """Return the current repository name as owner/name."""
    result = runner(["gh", "repo", "view", "--json", "nameWithOwner"])
    payload = cast("dict[str, object]", json.loads(result.stdout))
    return str(payload["nameWithOwner"])


def dict_items(value: object) -> list[dict[str, object]]:
    """Return the object entries of a JSON array, or nothing for any other value."""
    items = cast("list[object]", value) if isinstance(value, list) else []
    return [cast("dict[str, object]", item) for item in items if isinstance(item, dict)]


def required_check_names(protection: dict[str, object]) -> set[str]:
    """Return required status and check names from a branch protection payload."""
    required_status_checks = protection.get("required_status_checks")
    if not isinstance(required_status_checks, dict):
        return set()
    status_checks = cast("dict[str, object]", required_status_checks)

    names: set[str] = set()
    contexts = status_checks.get("contexts", [])
    if isinstance(contexts, list):
        names.update(str(context) for context in cast("list[object]", contexts))

    names.update(
        str(check["context"])
        for check in dict_items(status_checks.get("checks"))
        if check.get("context")
    )
    return names


def branch_rules(repo: str, branch: str, runner: GhRunner) -> list[dict[str, object]] | None:
    """Return the effective ruleset rules for a branch, or None if unreadable."""
    try:
        payload = gh_api_json(f"repos/{repo}/rules/branches/{branch}?per_page=100", runner)
    except subprocess.CalledProcessError:
        return None
    if not isinstance(payload, list):
        return None
    return dict_items(cast("list[object]", payload))


def ruleset_check_names(rules: Sequence[Mapping[str, object]]) -> set[str]:
    """Return required check names from effective ruleset rules."""
    names: set[str] = set()
    for rule in rules:
        parameters = rule.get("parameters")
        if rule.get("type") == "required_status_checks" and isinstance(parameters, dict):
            # The rule parameters use the same list-of-context shape as classic checks.
            checks = cast("dict[str, object]", parameters).get("required_status_checks")
            names |= required_check_names({"required_status_checks": {"checks": checks}})
    return names


def audit_branch_protection(
    repo: str, branch: str, runner: GhRunner
) -> tuple[list[AuditLine], set[str]]:
    """Combine classic protection and rulesets into result lines and required checks."""
    lines: list[AuditLine] = []
    classic: dict[str, object] | None = None
    try:
        classic = gh_api(f"repos/{repo}/branches/{branch}/protection", runner)
    except subprocess.CalledProcessError as error:
        # Any other failure, such as missing access, says nothing about protection.
        if "Branch not protected" not in str(error.stderr):
            lines.append(AuditLine(False, f"could not read classic branch protection for {branch}"))

    rules = branch_rules(repo, branch, runner)
    if rules is None:
        lines.append(AuditLine(False, f"could not read branch rules for {branch}"))
        rules = []

    names = required_check_names(classic or {}) | ruleset_check_names(rules)
    protected = (
        classic is not None
        or bool(ruleset_check_names(rules))
        or any(rule.get("type") in PROTECTIVE_RULE_TYPES for rule in rules)
    )
    if protected:
        lines.append(AuditLine(True, f"default branch protection is enabled for {branch}"))
    elif not lines:
        lines.append(AuditLine(False, f"default branch protection is missing for {branch}"))
    return lines, names


def available_secret_names(secrets_payload: dict[str, object]) -> set[str]:
    """Return repository secret names exposed by the GitHub Actions API."""
    return {
        str(secret["name"])
        for secret in dict_items(secrets_payload.get("secrets"))
        if isinstance(secret.get("name"), str)
    }


def audit_line(passed: bool, when_passed: str, when_failed: str) -> AuditLine:
    """Build a result line with the message that matches its outcome."""
    return AuditLine(passed, when_passed if passed else when_failed)


def requirement_lines(
    kind: str, found: str, required: Sequence[str], actual: set[str]
) -> list[AuditLine]:
    """Report whether each required check or secret exists."""
    return [
        audit_line(
            name in actual,
            f"required {kind} {found}: {name}",
            f"required {kind} missing: {name}",
        )
        for name in required
    ]


def audit_settings(
    repo: str,
    *,
    required_checks: Sequence[str] = DEFAULT_REQUIRED_CHECKS,
    required_secrets: Sequence[str] = DEFAULT_REQUIRED_SECRETS,
    runner: GhRunner = run_gh,
) -> list[AuditLine]:
    """Audit repository settings that the GitHub API exposes reliably."""
    repo_payload = gh_api(f"repos/{repo}", runner)
    default_branch = str(repo_payload.get("default_branch", ""))
    branch_message = f"default branch is {default_branch}, expected master"
    checks: list[AuditLine] = [
        AuditLine(default_branch == "master", branch_message),
        audit_line(
            repo_payload.get("allow_auto_merge") is True,
            "repository auto-merge is enabled",
            "repository auto-merge is disabled",
        ),
        audit_line(
            repo_payload.get("allow_rebase_merge") is True,
            "rebase merge is enabled",
            "rebase merge is disabled",
        ),
        audit_line(
            repo_payload.get("allow_merge_commit") is False,
            "merge commits are disabled",
            "merge commits are enabled",
        ),
        audit_line(
            repo_payload.get("allow_squash_merge") is False,
            "squash merges are disabled",
            "squash merges are enabled",
        ),
    ]

    protection_lines, actual_required_checks = audit_branch_protection(repo, default_branch, runner)
    checks.extend(protection_lines)
    checks.extend(requirement_lines("check", "present", required_checks, actual_required_checks))

    secrets_payload = gh_api(f"repos/{repo}/actions/secrets", runner)
    actual_secrets = available_secret_names(secrets_payload)
    checks.extend(requirement_lines("secret", "available", required_secrets, actual_secrets))
    return checks


def main(argv: Sequence[str] | None = None, *, run_gh: GhRunner = run_gh) -> int:
    """Run the GitHub settings audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo", help="repository to audit as owner/name; defaults to gh repo view"
    )
    parser.add_argument(
        "--required-check",
        action="append",
        dest="required_checks",
        help="required branch protection check name; repeat to override defaults",
    )
    parser.add_argument(
        "--required-secret",
        action="append",
        dest="required_secrets",
        help="required repository secret name; repeat to override defaults",
    )
    args = parser.parse_args(argv)

    repo = args.repo or current_repo(run_gh)
    checks = audit_settings(
        repo,
        required_checks=args.required_checks or DEFAULT_REQUIRED_CHECKS,
        required_secrets=args.required_secrets or DEFAULT_REQUIRED_SECRETS,
        runner=run_gh,
    )
    for check in checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"{status} {check.message}")
    return 0 if all(check.passed for check in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
