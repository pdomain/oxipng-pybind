"""Tests for the GitHub repository settings audit helper."""

from __future__ import annotations

import subprocess

import pytest

from scripts import audit_github_settings
from tests.helpers.automation import completed_json


def test_audit_github_settings_accepts_expected_settings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    payloads: dict[str, object] = {
        "repos/example/oxipng-pybind": {
            "default_branch": "master",
            "allow_auto_merge": True,
            "allow_rebase_merge": True,
            "allow_merge_commit": False,
            "allow_squash_merge": False,
        },
        "repos/example/oxipng-pybind/rules/branches/master?per_page=100": [],
        "repos/example/oxipng-pybind/branches/master/protection": {
            "required_status_checks": {
                "contexts": [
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
                ],
                "checks": [],
            }
        },
        "repos/example/oxipng-pybind/actions/secrets": {
            "secrets": [
                {"name": "DEPENDENCY_REFRESH_TOKEN"},
                {"name": "UPSTREAM_BUMP_TOKEN"},
            ]
        },
    }

    def run(command: list[str]) -> subprocess.CompletedProcess[str]:
        return completed_json(payloads[command[-1]])

    assert audit_github_settings.main(["--repo", "example/oxipng-pybind"], run_gh=run) == 0
    output = capsys.readouterr().out
    assert "PASS default branch is master" in output
    assert "PASS required check present: pre-commit checks" in output
    assert "PASS required check present: public api py3.10" in output
    assert "PASS merge commits are disabled" in output
    assert "PASS squash merges are disabled" in output
    assert "PASS required secret available: UPSTREAM_BUMP_TOKEN" in output


def test_audit_github_settings_reports_failed_checks(
    capsys: pytest.CaptureFixture[str],
) -> None:
    payloads: dict[str, object] = {
        "repos/example/oxipng-pybind": {
            "default_branch": "develop",
            "allow_auto_merge": False,
            "allow_rebase_merge": False,
            "allow_merge_commit": True,
            "allow_squash_merge": True,
        },
        "repos/example/oxipng-pybind/rules/branches/develop?per_page=100": [],
        "repos/example/oxipng-pybind/branches/develop/protection": {
            "required_status_checks": {"contexts": ["lint"], "checks": []}
        },
        "repos/example/oxipng-pybind/actions/secrets": {"secrets": []},
    }

    def run(command: list[str]) -> subprocess.CompletedProcess[str]:
        return completed_json(payloads[command[-1]])

    assert audit_github_settings.main(["--repo", "example/oxipng-pybind"], run_gh=run) == 1
    output = capsys.readouterr().out
    assert "FAIL default branch is develop, expected master" in output
    assert "FAIL repository auto-merge is disabled" in output
    assert "FAIL rebase merge is disabled" in output
    assert "FAIL merge commits are enabled" in output
    assert "FAIL squash merges are enabled" in output
    assert "FAIL required check missing: pre-commit checks" in output
    assert "FAIL required check missing: public api py3.10" in output
    assert "FAIL required secret missing: DEPENDENCY_REFRESH_TOKEN" in output


REPO = "repos/example/oxipng-pybind"
NOT_PROTECTED = "gh: Branch not protected (HTTP 404)"
SERVER_ERROR = "gh: Server Error (HTTP 502)"


def status_rule(*contexts: str) -> dict[str, object]:
    checks = [{"context": context, "integration_id": 15368} for context in contexts]
    return {"type": "required_status_checks", "parameters": {"required_status_checks": checks}}


def run_audit(protection: object, rules: object, *required: str) -> dict[str, bool]:
    """Audit a fake repository; a string payload is the stderr of a failed call."""
    payloads: dict[str, object] = {
        REPO: {"default_branch": "master"},
        f"{REPO}/branches/master/protection": protection,
        f"{REPO}/rules/branches/master?per_page=100": rules,
        f"{REPO}/actions/secrets": {"secrets": []},
    }

    def run(command: list[str]) -> subprocess.CompletedProcess[str]:
        payload = payloads[command[-1]]
        if isinstance(payload, str):
            raise subprocess.CalledProcessError(1, command, stderr=payload)
        return completed_json(payload)

    lines = audit_github_settings.audit_settings(
        "example/oxipng-pybind", required_checks=required, required_secrets=(), runner=run
    )
    return {line.message: line.passed for line in lines}


def test_ruleset_alone_protects_branch_and_provides_checks() -> None:
    rules = [status_rule("python tests"), {"type": "pull_request"}, {"type": "deletion"}]

    results = run_audit(NOT_PROTECTED, rules, "python tests", "rust tests")

    assert results["default branch protection is enabled for master"]
    assert results["required check present: python tests"]
    assert not results["required check missing: rust tests"]


def test_required_status_checks_rule_alone_protects_branch() -> None:
    results = run_audit(NOT_PROTECTED, [status_rule("python tests")])

    assert results["default branch protection is enabled for master"]


def test_required_checks_are_union_of_classic_and_ruleset() -> None:
    classic = {"required_status_checks": {"contexts": ["rust tests"]}}

    results = run_audit(classic, [status_rule("python tests")], "python tests", "rust tests")

    assert results["required check present: python tests"]
    assert results["required check present: rust tests"]


@pytest.mark.parametrize("rules", [[], [status_rule()], [{"type": "commit_message_pattern"}]])
def test_rules_that_do_not_protect_leave_branch_unprotected(rules: list[object]) -> None:
    results = run_audit(NOT_PROTECTED, rules)

    assert not results["default branch protection is missing for master"]


@pytest.mark.parametrize("rules", [SERVER_ERROR, {"message": "unexpected"}])
def test_unreadable_rules_fail_even_with_classic_protection(rules: object) -> None:
    results = run_audit({}, rules)

    assert not results["could not read branch rules for master"]


def test_unreadable_classic_protection_fails_even_with_ruleset() -> None:
    results = run_audit(SERVER_ERROR, [{"type": "pull_request"}])

    assert not results["could not read classic branch protection for master"]
