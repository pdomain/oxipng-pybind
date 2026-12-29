"""File and update the GitHub issue that tracks upstream surface triage."""

from __future__ import annotations

import contextlib
import json
import subprocess
from pathlib import Path

from scripts.commands import run_captured, run_streamed

ROOT = Path(__file__).resolve().parents[2]

UPSTREAM_SURFACE_LABEL = "upstream-surface"
UPSTREAM_SURFACE_LABEL_COLOR = "BFD4F2"
UPSTREAM_SURFACE_LABEL_DESCRIPTION = "Upstream oxipng surface change awaiting triage"


def issue_body(version: str, report: str) -> str:
    """Build the upstream-surface triage issue body."""
    return f"""Upstream version: {version}

Detected surface report:

{report}

Triage checklist:

- [ ] expose now
- [ ] defer and document
- [ ] reject as intentionally unsupported
"""


def ensure_label(name: str, *, color: str, description: str) -> None:
    """Ensure a GitHub label exists, creating it if necessary.

    Uses ``--force`` so ``gh label create`` is idempotent.  If the command
    still exits non-zero for any reason (e.g. a permissions error on a fork),
    the error is swallowed so that callers can proceed with issue creation.
    """
    with contextlib.suppress(subprocess.CalledProcessError):
        run_streamed(
            [
                "gh",
                "label",
                "create",
                name,
                "--color",
                color,
                "--description",
                description,
                "--force",
            ],
            cwd=ROOT,
        )


def find_surface_issue(version: str) -> int | None:
    """Find an open upstream-surface issue for a specific version."""
    command = [
        "gh",
        "issue",
        "list",
        "--label",
        "upstream-surface",
        "--state",
        "open",
        "--json",
        "number,title",
    ]
    result = run_captured(command, cwd=ROOT, check=True)
    title = f"Evaluate upstream oxipng {version} surface changes"
    for issue in json.loads(result.stdout):
        if issue.get("title") == title:
            return int(issue["number"])
    return None


def upsert_surface_issue(version: str, report_path: Path) -> None:
    """Create or update the upstream-surface triage issue for a version."""
    report = report_path.read_text(encoding="utf-8")
    title = f"Evaluate upstream oxipng {version} surface changes"
    body = issue_body(version, report)
    existing = find_surface_issue(version)
    if existing is None:
        ensure_label(
            UPSTREAM_SURFACE_LABEL,
            color=UPSTREAM_SURFACE_LABEL_COLOR,
            description=UPSTREAM_SURFACE_LABEL_DESCRIPTION,
        )
        run_streamed(
            [
                "gh",
                "issue",
                "create",
                "--title",
                title,
                "--label",
                UPSTREAM_SURFACE_LABEL,
                "--body",
                body,
            ],
            cwd=ROOT,
        )
    else:
        run_streamed(["gh", "issue", "edit", str(existing), "--body", body], cwd=ROOT)
