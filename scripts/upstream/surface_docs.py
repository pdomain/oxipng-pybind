"""Describe new upstream surface in the pull request body and the docs."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

ROOT = Path(__file__).resolve().parents[2]


def pr_body(report: dict[str, Any]) -> str:
    """Render a concise PR body section."""
    lines = ["## Upstream Surface Scan", ""]
    if report["blocking"]:
        lines.append("Blocking exposed-surface changes were detected.")
    elif has_new_unexposed(report):
        lines.append("New upstream surface is documented as unexposed for triage.")
    else:
        lines.append("No upstream surface changes were detected.")
    lines.append("")
    lines.append(f"Upstream version: {report['upstream_version']}")
    return "\n".join(lines) + "\n"


def _new_cli_args(report: Mapping[str, Any]) -> list[str]:
    cli_report = report.get("cli")
    if not isinstance(cli_report, dict):
        return []
    raw_args = cast("dict[str, Any]", cli_report).get("new_upstream_args", [])
    return (
        [str(arg) for arg in cast("list[object]", raw_args)] if isinstance(raw_args, list) else []
    )


def has_new_unexposed(report: dict[str, Any]) -> bool:
    """Return whether the report has new upstream items."""
    return (
        bool(report["new_upstream_options"])
        or bool(_new_cli_args(report))
        or any(values["new_upstream_variants"] for values in report["enums"].values())
    )


def append_generated_docs(report: dict[str, Any], root: Path = ROOT) -> None:
    """Append generated unexposed-surface notes to active docs."""
    if not has_new_unexposed(report):
        return

    version = report["upstream_version"]
    lines = [f"\n### oxipng {version}\n\n"]
    lines.extend(f"- `Options.{option}`\n" for option in report["new_upstream_options"])
    for enum_name, enum_report in report["enums"].items():
        lines.extend(
            f"- `{enum_name}::{variant}`\n" for variant in enum_report["new_upstream_variants"]
        )
    lines.extend(f"- `CLI::{arg}`\n" for arg in _new_cli_args(report))
    addition = "".join(lines)

    for relative in (
        "docs/architecture/api-compatibility.md",
        "docs/architecture/options-surface.md",
    ):
        path = root / relative
        text = path.read_text(encoding="utf-8")
        if f"### oxipng {version}" not in text:
            path.write_text(text.rstrip() + "\n" + addition, encoding="utf-8")

    _add_changelog_note(version, root / "CHANGELOG.md")


def _add_changelog_note(version: object, changelog: Path) -> None:
    marker = "## Release Notes\n"
    note = f"- Documented new unexposed upstream surface for oxipng {version}.\n"
    # One open handle, so no separate existence check can go stale before the write.
    try:
        handle = changelog.open("r+", encoding="utf-8")
    except FileNotFoundError:
        return
    with handle:
        text = handle.read()
        if marker in text and note not in text:
            handle.seek(0)
            handle.write(text.replace(marker, marker + "\n" + note, 1))
            handle.truncate()
