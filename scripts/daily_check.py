#!/usr/bin/env python3
"""Run local daily dependency, upstream, and repository health checks."""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

ROOT = Path(__file__).resolve().parents[1]
KNOWN_PILLOW_ADVISORY_ID = "GHSA-rr9w-vmjp-9cg9"
KNOWN_PILLOW_ADVISORY_LABEL = f"pillow 13.0.0 ({KNOWN_PILLOW_ADVISORY_ID})"
DEFAULT_DIVISION = "oxipng-pybind"
DEFAULT_REPO = "oxipng-pybind"

BriefSeverity = Literal["info", "decision", "blocker"]


@dataclass(frozen=True)
class CommandResult:
    """Result of executing a subprocess command."""

    returncode: int
    stdout: str
    stderr: str

    @property
    def combined_output(self) -> str:
        """Return trimmed combined stdout and stderr."""
        parts = [part.strip() for part in (self.stdout, self.stderr) if part.strip()]
        return "\n".join(parts)


@dataclass(frozen=True)
class ReleaseVerdict:
    """Structured release-judgment verdict from classify_dependency_refresh.py."""

    release_needed: bool
    label: str
    reason: str

    def to_dict(self) -> dict[str, bool | str]:
        """Return a JSON-serializable dictionary."""
        return {
            "release_needed": self.release_needed,
            "label": self.label,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class CheckOutcome:
    """Outcome of a single daily health check."""

    name: str
    passed: bool
    detail: str
    known_advisories: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable dictionary."""
        return {
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
            "known_advisories": list(self.known_advisories),
        }


@dataclass(frozen=True)
class BriefTarget:
    """Routing metadata for agent-ops brief add."""

    division: str = DEFAULT_DIVISION
    repo: str = DEFAULT_REPO
    run_id: str | None = None


DEFAULT_BRIEF_TARGET = BriefTarget()
UNKNOWN_VERDICT = ReleaseVerdict(
    release_needed=False, label="unknown", reason="The dependency refresh did not finish."
)


@dataclass(frozen=True)
class BriefPayload:
    """Structured agent-ops brief payload."""

    division: str
    repo: str
    severity: BriefSeverity
    title: str
    summary: str
    run_id: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        """Return a JSON-serializable dictionary."""
        return {
            "division": self.division,
            "repo": self.repo,
            "severity": self.severity,
            "title": self.title,
            "summary": self.summary,
            "run_id": self.run_id,
        }


@dataclass(frozen=True)
class DailyCheckReport:
    """Aggregated report for a local daily check run."""

    ok: bool
    verdict: ReleaseVerdict
    checks: tuple[CheckOutcome, ...]
    known_advisories: tuple[str, ...]
    brief: BriefPayload | None

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable dictionary."""
        return {
            "ok": self.ok,
            "verdict": self.verdict.to_dict(),
            "checks": [check.to_dict() for check in self.checks],
            "known_advisories": list(self.known_advisories),
            "brief": self.brief.to_dict() if self.brief is not None else None,
        }

    def to_json(self) -> str:
        """Return the report formatted as a JSON string."""
        return json.dumps(self.to_dict(), indent=2)


def resolve_executable(name: str) -> str:
    """Resolve an executable path for subprocess calls."""
    if Path(name).is_absolute():
        return name
    executable = shutil.which(name)
    if executable is None:
        raise RuntimeError(f"unable to find executable: {name}")
    return executable


def run_command(command: Sequence[str], *, cwd: Path = ROOT) -> CommandResult:
    """Run a command without raising on non-zero exit."""
    resolved = [resolve_executable(command[0]), *command[1:]]
    completed = subprocess.run(  # noqa: S603
        resolved,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )
    return CommandResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def parse_release_verdict(stdout: str) -> ReleaseVerdict:
    """Parse JSON stdout from scripts/classify_dependency_refresh.py --json."""
    try:
        raw: object = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid release verdict JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise TypeError("release verdict JSON must be an object")
    mapping = cast("dict[object, object]", raw)
    release_needed = mapping.get("release_needed")
    label = mapping.get("label")
    reason = mapping.get("reason")
    if (
        not isinstance(release_needed, bool)
        or not isinstance(label, str)
        or not isinstance(reason, str)
    ):
        raise TypeError("release verdict JSON missing required fields")
    return ReleaseVerdict(
        release_needed=release_needed,
        label=label,
        reason=reason,
    )


def classify_release_verdict(
    *,
    base_ref: str = "HEAD",
    repo_root: Path = ROOT,
) -> ReleaseVerdict:
    """Invoke scripts/classify_dependency_refresh.py --json and parse the verdict."""
    script_path = repo_root / "scripts" / "classify_dependency_refresh.py"
    result = run_command(
        [sys.executable, str(script_path), "--base-ref", base_ref, "--json"],
        cwd=repo_root,
    )
    if result.returncode != 0:
        detail = result.combined_output or f"exit status {result.returncode}"
        raise RuntimeError(f"classify_dependency_refresh.py failed: {detail}")
    return parse_release_verdict(result.stdout)


def check_py_audit_lock(*, repo_root: Path = ROOT) -> CheckOutcome:
    """Run uv audit --locked, surfacing known pillow advisory without masking other failures."""
    raw = run_command(["uv", "audit", "--locked"], cwd=repo_root)
    if raw.returncode == 0:
        return CheckOutcome(
            name="py-audit-lock",
            passed=True,
            detail="No known Python dependency vulnerabilities.",
        )

    raw_output = raw.combined_output
    known_seen = KNOWN_PILLOW_ADVISORY_ID in raw_output
    filtered = run_command(
        ["uv", "audit", "--locked", "--ignore-until-fixed", KNOWN_PILLOW_ADVISORY_ID],
        cwd=repo_root,
    )
    if filtered.returncode == 0 and known_seen:
        return CheckOutcome(
            name="py-audit-lock",
            passed=True,
            detail=(
                f"Known dev-only advisory active: {KNOWN_PILLOW_ADVISORY_LABEL}; "
                "no unrelated vulnerabilities."
            ),
            known_advisories=(KNOWN_PILLOW_ADVISORY_LABEL,),
        )

    failure_detail = filtered.combined_output or raw_output or f"exit status {filtered.returncode}"
    advisories = (KNOWN_PILLOW_ADVISORY_LABEL,) if known_seen else ()
    return CheckOutcome(
        name="py-audit-lock",
        passed=False,
        detail=failure_detail,
        known_advisories=advisories,
    )


def check_command(name: str, command: Sequence[str], *, repo_root: Path = ROOT) -> CheckOutcome:
    """Run a check command and convert its exit status to a CheckOutcome."""
    result = run_command(command, cwd=repo_root)
    if result.returncode == 0:
        return CheckOutcome(name=name, passed=True, detail="ok")
    detail = result.combined_output or f"exit status {result.returncode}"
    return CheckOutcome(name=name, passed=False, detail=detail)


def run_checked(command: Sequence[str], *, cwd: Path) -> str:
    """Run a command, raise on non-zero exit, and return its stdout."""
    result = run_command(command, cwd=cwd)
    if result.returncode != 0:
        detail = result.combined_output or f"exit status {result.returncode}"
        raise RuntimeError(f"{' '.join(command)} failed: {detail}")
    return result.stdout


@contextlib.contextmanager
def detached_worktree(repo_root: Path) -> Generator[Path]:
    """Check out HEAD in a temporary worktree that is always removed."""
    with tempfile.TemporaryDirectory(prefix="oxipng-daily-") as scratch:
        tree = Path(scratch) / "tree"
        try:
            _ = run_checked(
                ["git", "worktree", "add", "--detach", str(tree), "HEAD"], cwd=repo_root
            )
            yield tree
        finally:
            _ = run_command(["git", "worktree", "remove", "--force", str(tree)], cwd=repo_root)


def check_freshness(
    *, base_ref: str = "HEAD", repo_root: Path = ROOT
) -> tuple[CheckOutcome, ReleaseVerdict, str | None]:
    """Refresh lockfiles in a temporary worktree; return its verdict and any newer oxipng."""
    name = "freshness"
    try:
        with detached_worktree(repo_root) as tree:
            _ = run_checked(["cargo", "update"], cwd=tree)
            _ = run_checked(["uv", "lock", "--upgrade"], cwd=tree)
            changed = run_checked(["git", "diff", "--name-only", "HEAD", "--"], cwd=tree).split()
            verdict = classify_release_verdict(base_ref=base_ref, repo_root=tree)
            # Offline, cargo info answers from a stale index and still succeeds, so it must
            # follow cargo update. It may also rewrite Cargo.lock, so keep it in the worktree.
            info = run_checked(["cargo", "info", "oxipng"], cwd=tree)
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        return CheckOutcome(name=name, passed=False, detail=str(exc)), UNKNOWN_VERDICT, None
    match = re.search(r"^version: (\S+)(?: \(latest (\S+)\))?", info, re.MULTILINE)
    if match is None:
        detail = "cargo info printed no oxipng version"
        return CheckOutcome(name=name, passed=False, detail=detail), UNKNOWN_VERDICT, None
    locked, latest = match.group(1), match.group(2)
    updates = f"Updates available in {', '.join(changed)}." if changed else "Lockfiles are current."
    detail = f"{updates} oxipng {locked} is locked; latest is {latest or locked}."
    return CheckOutcome(name=name, passed=True, detail=detail), verdict, latest


def build_brief_payload(
    *,
    verdict: ReleaseVerdict,
    checks: Sequence[CheckOutcome],
    known_advisories: Sequence[str],
    target: BriefTarget = DEFAULT_BRIEF_TARGET,
    new_upstream: str | None = None,
) -> BriefPayload | None:
    """Build an agent-ops brief payload when action or owner review is needed."""
    failed = [check for check in checks if not check.passed]
    notes = f" Known advisories: {', '.join(known_advisories)}." if known_advisories else ""
    if new_upstream is not None:
        notes = f" Upstream oxipng {new_upstream} is available.{notes}"
    if failed:
        failed_names = ", ".join(check.name for check in failed)
        first_detail = failed[0].detail.splitlines()[0] if failed[0].detail else "failed"
        summary = (
            f"Daily check failed ({failed_names}: {first_detail}). "
            f"Release verdict: {verdict.label} ({verdict.reason}).{notes}"
        )
        return BriefPayload(
            division=target.division,
            repo=target.repo,
            severity="blocker",
            title=f"daily-check: failed ({failed_names})",
            summary=summary,
            run_id=target.run_id,
        )

    if verdict.release_needed or new_upstream is not None:
        action = verdict.label if new_upstream is None else f"upstream oxipng {new_upstream}"
        summary = (
            f"Release verdict: {verdict.label} ({verdict.reason}). "
            f"All local daily checks passed.{notes}"
        )
        return BriefPayload(
            division=target.division,
            repo=target.repo,
            severity="decision",
            title=f"daily-check: {action}",
            summary=summary,
            run_id=target.run_id,
        )

    return None


def emit_agent_ops_brief(payload: BriefPayload, *, repo_root: Path = ROOT) -> CommandResult:
    """File a structured brief using `agent-ops brief add`."""
    command = [
        "agent-ops",
        "brief",
        "add",
        "--division",
        payload.division,
        "--repo",
        payload.repo,
        "--severity",
        payload.severity,
        "--title",
        payload.title,
        "--summary",
        payload.summary,
    ]
    if payload.run_id:
        command.extend(["--run", payload.run_id])
    return run_command(command, cwd=repo_root)


def run_daily_checks(
    *,
    base_ref: str = "HEAD",
    repo_root: Path = ROOT,
    target: BriefTarget = DEFAULT_BRIEF_TARGET,
    emit_brief: bool = True,
) -> DailyCheckReport:
    """Execute all local daily checks and optionally emit an agent-ops brief."""
    freshness, verdict, new_upstream = check_freshness(base_ref=base_ref, repo_root=repo_root)
    checks = (
        freshness,
        check_command("rust-deny", ["cargo", "deny", "check"], repo_root=repo_root),
        check_py_audit_lock(repo_root=repo_root),
        check_command(
            "override-audit",
            ["uv", "run", "--no-sync", "--group", "dev", "scripts/audit_dependency_overrides.py"],
            repo_root=repo_root,
        ),
        check_command(
            "check-cli-parity",
            [
                "uv",
                "run",
                "--no-sync",
                "--group",
                "dev",
                "python",
                "scripts/scan_upstream_surface.py",
                "--check-cli",
            ],
            repo_root=repo_root,
        ),
        check_command(
            "third-party-notices",
            [
                "uv",
                "run",
                "--no-sync",
                "--group",
                "dev",
                "scripts/generate_third_party_notices.py",
                "--check",
            ],
            repo_root=repo_root,
        ),
    )
    known_advisories = tuple(
        dict.fromkeys(advisory for check in checks for advisory in check.known_advisories)
    )
    brief = build_brief_payload(
        verdict=verdict,
        checks=checks,
        known_advisories=known_advisories,
        target=target,
        new_upstream=new_upstream,
    )
    if emit_brief and brief is not None:
        brief_result = emit_agent_ops_brief(brief, repo_root=repo_root)
        if brief_result.returncode != 0:
            detail = brief_result.combined_output or f"exit status {brief_result.returncode}"
            raise RuntimeError(f"agent-ops brief add failed: {detail}")

    ok = all(check.passed for check in checks)
    return DailyCheckReport(
        ok=ok,
        verdict=verdict,
        checks=checks,
        known_advisories=known_advisories,
        brief=brief,
    )


def format_text_report(report: DailyCheckReport) -> str:
    """Format a human-readable summary of the daily check report."""
    lines = [
        f"daily-check: {'ok' if report.ok else 'failed'}",
        f"release-verdict: {report.verdict.label} (release_needed={str(report.verdict.release_needed).lower()}) — {report.verdict.reason}",
    ]
    for check in report.checks:
        status = "PASS" if check.passed else "FAIL"
        lines.append(f"  [{status}] {check.name}: {check.detail}")
    if report.known_advisories:
        lines.append(f"known-advisories: {', '.join(report.known_advisories)}")
    if report.brief is not None:
        lines.append(f"brief: [{report.brief.severity}] {report.brief.title}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for local daily checks."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", default="HEAD", help="Git base ref for release judgment.")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=ROOT,
        help="Repository root directory.",
    )
    parser.add_argument(
        "--division",
        default=DEFAULT_DIVISION,
        help="agent-ops division for filed briefs.",
    )
    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help="agent-ops repo label for filed briefs.",
    )
    parser.add_argument("--run-id", default=None, help="Optional agent-ops run ID.")
    parser.add_argument(
        "--no-brief",
        action="store_true",
        help="Compute brief payload without calling agent-ops brief add.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the full daily check report as JSON.",
    )
    args = parser.parse_args(argv)

    target = BriefTarget(
        division=str(args.division),
        repo=str(args.repo),
        run_id=str(args.run_id) if args.run_id is not None else None,
    )
    report = run_daily_checks(
        base_ref=str(args.base_ref),
        repo_root=Path(args.repo_root),
        target=target,
        emit_brief=not bool(args.no_brief),
    )
    print(report.to_json() if args.json else format_text_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
