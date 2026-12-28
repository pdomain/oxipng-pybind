"""Tests for scripts/daily_check.py."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from scripts import daily_check

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def _ok_result(stdout: str = "") -> daily_check.CommandResult:
    return daily_check.CommandResult(returncode=0, stdout=stdout, stderr="")


def _fail_result(stderr: str = "", stdout: str = "", code: int = 1) -> daily_check.CommandResult:
    return daily_check.CommandResult(returncode=code, stdout=stdout, stderr=stderr)


def test_parse_release_verdict_parses_valid_json() -> None:
    """Valid JSON from classify_dependency_refresh.py --json parses cleanly."""
    payload = json.dumps(
        {
            "release_needed": True,
            "label": "release-needed",
            "reason": "Cargo.toml changed.",
        }
    )

    verdict = daily_check.parse_release_verdict(payload)

    assert verdict == daily_check.ReleaseVerdict(
        release_needed=True,
        label="release-needed",
        reason="Cargo.toml changed.",
    )


def test_parse_release_verdict_rejects_invalid_payloads() -> None:
    """Malformed or incomplete verdict JSON raises ValueError."""
    with pytest.raises(ValueError, match="invalid release verdict JSON"):
        daily_check.parse_release_verdict("{not-json")

    with pytest.raises(TypeError, match="missing required fields"):
        daily_check.parse_release_verdict(json.dumps({"release_needed": "yes", "label": "x"}))


def test_check_py_audit_lock_surfaces_known_pillow_advisory_transparently(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Known pillow 13.0.0 advisory is recorded without failing the audit."""
    calls: list[list[str]] = []

    def fake_run(command: Sequence[str], *, cwd: Path = tmp_path) -> daily_check.CommandResult:
        del cwd
        calls.append(list(command))
        if "--ignore-until-fixed" not in command:
            return _fail_result(
                stdout="Found 1 known vulnerability: pillow 13.0.0 GHSA-rr9w-vmjp-9cg9"
            )
        return _ok_result("Found no known vulnerabilities")

    monkeypatch.setattr(daily_check, "run_command", fake_run)

    outcome = daily_check.check_py_audit_lock(repo_root=tmp_path)

    assert outcome.passed is True
    assert outcome.known_advisories == (daily_check.KNOWN_PILLOW_ADVISORY_LABEL,)
    assert daily_check.KNOWN_PILLOW_ADVISORY_ID in outcome.detail
    assert len(calls) == 2
    assert calls[0] == ["uv", "audit", "--locked"]
    assert calls[1] == [
        "uv",
        "audit",
        "--locked",
        "--ignore-until-fixed",
        daily_check.KNOWN_PILLOW_ADVISORY_ID,
    ]


def test_check_py_audit_lock_does_not_mask_unrelated_advisories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Unrelated vulnerabilities still fail even when the known pillow advisory is present."""

    def fake_run(command: Sequence[str], *, cwd: Path = tmp_path) -> daily_check.CommandResult:
        del cwd
        if "--ignore-until-fixed" not in command:
            return _fail_result(
                stdout="pillow 13.0.0 GHSA-rr9w-vmjp-9cg9\nurllib3 2.0.0 GHSA-9999-xxxx-yyyy"
            )
        return _fail_result(stdout="urllib3 2.0.0 GHSA-9999-xxxx-yyyy")

    monkeypatch.setattr(daily_check, "run_command", fake_run)

    outcome = daily_check.check_py_audit_lock(repo_root=tmp_path)

    assert outcome.passed is False
    assert "GHSA-9999-xxxx-yyyy" in outcome.detail
    assert outcome.known_advisories == (daily_check.KNOWN_PILLOW_ADVISORY_LABEL,)


def test_run_daily_checks_clean_run_emits_no_brief(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Clean daily run with no release needed succeeds and files no brief."""
    commands: list[list[str]] = []

    def fake_run(command: Sequence[str], *, cwd: Path = tmp_path) -> daily_check.CommandResult:
        del cwd
        cmd = list(command)
        commands.append(cmd)
        if any("classify_dependency_refresh.py" in part for part in cmd):
            assert "--json" in cmd
            return _ok_result(
                json.dumps(
                    {
                        "release_needed": False,
                        "label": "no-release-needed",
                        "reason": "No published runtime dependency changes detected.",
                    }
                )
            )
        return _ok_result("ok")

    monkeypatch.setattr(daily_check, "run_command", fake_run)

    report = daily_check.run_daily_checks(repo_root=tmp_path, emit_brief=True)

    assert report.ok is True
    assert report.verdict.release_needed is False
    assert report.brief is None
    assert not any(cmd[0] == "agent-ops" for cmd in commands)


def test_run_daily_checks_release_needed_emits_decision_brief(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Passing checks with release_needed=True emit a decision brief for oxipng-pybind."""
    brief_calls: list[list[str]] = []

    def fake_run(command: Sequence[str], *, cwd: Path = tmp_path) -> daily_check.CommandResult:
        del cwd
        cmd = list(command)
        if any("classify_dependency_refresh.py" in part for part in cmd):
            return _ok_result(
                json.dumps(
                    {
                        "release_needed": True,
                        "label": "release-needed",
                        "reason": "Cargo.toml changed.",
                    }
                )
            )
        if cmd[0] == "uv" and cmd[1] == "audit" and "--ignore-until-fixed" not in cmd:
            return _fail_result(stdout=f"pillow 13.0.0 {daily_check.KNOWN_PILLOW_ADVISORY_ID}")
        if cmd[0] == "agent-ops":
            brief_calls.append(cmd)
            return _ok_result("brief added")
        return _ok_result("ok")

    monkeypatch.setattr(daily_check, "run_command", fake_run)

    report = daily_check.run_daily_checks(repo_root=tmp_path, emit_brief=True)

    assert report.ok is True
    assert report.brief is not None
    assert report.brief.severity == "decision"
    assert report.brief.division == "oxipng-pybind"
    assert daily_check.KNOWN_PILLOW_ADVISORY_LABEL in report.brief.summary
    assert len(brief_calls) == 1
    assert brief_calls[0][:5] == ["agent-ops", "brief", "add", "--division", "oxipng-pybind"]
    assert "--severity" in brief_calls[0]
    assert brief_calls[0][brief_calls[0].index("--severity") + 1] == "decision"


def test_run_daily_checks_failure_emits_blocker_brief_and_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failing check emits a blocker brief and returns exit code 1 from main()."""
    brief_calls: list[list[str]] = []

    def fake_run(command: Sequence[str], *, cwd: Path = tmp_path) -> daily_check.CommandResult:
        del cwd
        cmd = list(command)
        if any("classify_dependency_refresh.py" in part for part in cmd):
            return _ok_result(
                json.dumps(
                    {
                        "release_needed": False,
                        "label": "no-release-needed",
                        "reason": "No published runtime dependency changes detected.",
                    }
                )
            )
        if cmd[:3] == ["cargo", "deny", "check"]:
            return _fail_result(stderr="advisories FAILED")
        if cmd[0] == "agent-ops":
            brief_calls.append(cmd)
            return _ok_result("brief added")
        return _ok_result("ok")

    monkeypatch.setattr(daily_check, "run_command", fake_run)

    exit_code = daily_check.main(["--repo-root", str(tmp_path), "--json"])

    assert exit_code == 1
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["ok"] is False
    assert parsed["brief"]["severity"] == "blocker"
    assert "rust-deny" in parsed["brief"]["title"]
    assert len(brief_calls) == 1
    assert brief_calls[0][brief_calls[0].index("--severity") + 1] == "blocker"
