"""Tests for scripts/daily_check.py."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from scripts import daily_check, daily_report

if TYPE_CHECKING:
    from collections.abc import Sequence


def _ok_result(stdout: str = "") -> daily_check.CommandResult:
    return daily_check.CommandResult(returncode=0, stdout=stdout, stderr="")


UPSTREAM_CURRENT = "oxipng #png\nversion: 10.2.1\nrust-version: 1.88.0\n"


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

    verdict = daily_report.parse_release_verdict(payload)

    assert verdict == daily_report.ReleaseVerdict(
        release_needed=True,
        label="release-needed",
        reason="Cargo.toml changed.",
    )


def test_parse_release_verdict_rejects_invalid_payloads() -> None:
    """Malformed or incomplete verdict JSON raises ValueError."""
    with pytest.raises(ValueError, match="invalid release verdict JSON"):
        daily_report.parse_release_verdict("{not-json")

    with pytest.raises(TypeError, match="missing required fields"):
        daily_report.parse_release_verdict(json.dumps({"release_needed": "yes", "label": "x"}))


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
        if cmd[:2] == ["cargo", "info"]:
            return _ok_result(UPSTREAM_CURRENT)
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
        if cmd[:2] == ["cargo", "info"]:
            return _ok_result(UPSTREAM_CURRENT)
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
        if cmd[:2] == ["cargo", "info"]:
            return _ok_result(UPSTREAM_CURRENT)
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


def _report(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    upstream: str = UPSTREAM_CURRENT,
    changed: str = "",
    failing: tuple[str, ...] = ("nothing",),
) -> tuple[daily_report.DailyCheckReport, list[list[str]]]:
    """Run the daily checks with every subprocess faked and no release needed."""
    commands: list[list[str]] = []
    verdict = {"release_needed": False, "label": "no-release-needed", "reason": "Tooling only."}

    def fake_run(command: Sequence[str], *, cwd: Path = tmp_path) -> daily_check.CommandResult:
        del cwd
        cmd = list(command)
        commands.append(cmd)
        if tuple(cmd[: len(failing)]) == failing:
            return _fail_result(stderr="network unreachable")
        if any("classify_dependency_refresh.py" in part for part in cmd):
            return _ok_result(json.dumps(verdict))
        if cmd[:2] == ["cargo", "info"]:
            return _ok_result(upstream)
        return _ok_result(changed if cmd[:2] == ["git", "diff"] else "ok")

    monkeypatch.setattr(daily_check, "run_command", fake_run)
    return daily_check.run_daily_checks(repo_root=tmp_path, emit_brief=False), commands


def test_tooling_only_refresh_is_reported_without_brief(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Tooling lockfile updates appear in the report but file nothing."""
    report, _ = _report(monkeypatch, tmp_path, changed="uv.lock\n")

    assert report.brief is None
    assert "Updates available in uv.lock." in daily_report.format_text_report(report)


def test_new_upstream_version_files_decision_brief(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A newer upstream crate needs a decision even when no dependency release does."""
    report, _ = _report(monkeypatch, tmp_path, upstream="version: 10.2.1 (latest 10.10.0)\n")

    assert report.ok is True
    assert report.brief is not None
    assert report.brief.severity == "decision"
    assert report.brief.title == "daily-check: upstream oxipng 10.10.0"


@pytest.mark.parametrize(
    "failing",
    [("git", "worktree", "add"), ("cargo", "update"), ("uv", "lock"), ("cargo", "info")],
)
def test_freshness_tool_failure_is_a_failed_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failing: tuple[str, ...]
) -> None:
    """A tool or network failure fails its check and still removes the worktree."""
    report, commands = _report(monkeypatch, tmp_path, failing=failing)

    assert [check.name for check in report.checks if not check.passed] == ["freshness"]
    assert report.brief is not None
    assert "network unreachable" in report.brief.summary
    assert any(cmd[:3] == ["git", "worktree", "remove"] for cmd in commands)


def test_unreadable_upstream_version_is_a_failed_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Changed cargo output fails the check instead of reading as current."""
    report, _ = _report(monkeypatch, tmp_path, upstream="unexpected")

    assert [check.name for check in report.checks if not check.passed] == ["freshness"]


def _git(repo: Path, *args: str) -> str:
    git = shutil.which("git")
    assert git is not None
    completed = subprocess.run(  # noqa: S603  # fixed argv from this test
        [git, "-c", "user.name=t", "-c", "user.email=t@invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout


def test_freshness_judges_refreshed_worktree_not_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The verdict comes from the refreshed worktree, and the checkout stays untouched."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    classifier = Path(daily_check.__file__).with_name("classify_dependency_refresh.py")
    _ = shutil.copy(classifier, repo / "scripts")
    _ = (repo / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
    _ = (repo / "pyproject.toml").write_text("[project]\ndependencies = []\n", encoding="utf-8")
    _ = _git(repo, "init", "--quiet")
    _ = _git(repo, "add", ".")
    _ = _git(repo, "commit", "--quiet", "--no-verify", "-m", "init")
    real_run = daily_check.run_command

    def fake_run(command: Sequence[str], *, cwd: Path = repo) -> daily_check.CommandResult:
        if list(command) == ["cargo", "update"]:
            _ = (cwd / "Cargo.toml").write_text("[package]\n# new\n", encoding="utf-8")
            return _ok_result()
        if list(command) == ["uv", "lock", "--upgrade"]:
            return _ok_result()
        if list(command) == ["cargo", "info", "oxipng"]:
            assert "# new" in (cwd / "Cargo.toml").read_text(encoding="utf-8")
            return _ok_result(UPSTREAM_CURRENT)
        assert command[0] in {"git", sys.executable}
        return real_run(command, cwd=cwd)

    monkeypatch.setattr(daily_check, "run_command", fake_run)

    check, verdict, _ = daily_check.check_freshness(repo_root=repo)

    assert check.detail.startswith("Updates available in Cargo.toml.")
    assert verdict.release_needed is True
    assert _git(repo, "status", "--porcelain") == ""
    assert len(_git(repo, "worktree", "list").splitlines()) == 1
