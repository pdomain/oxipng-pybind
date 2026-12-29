"""Report model, release verdict parsing, and brief text for the local daily check."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

if TYPE_CHECKING:
    from collections.abc import Sequence

DEFAULT_DIVISION = "oxipng-pybind"
DEFAULT_REPO = "oxipng-pybind"

BriefSeverity = Literal["info", "decision", "blocker"]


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
