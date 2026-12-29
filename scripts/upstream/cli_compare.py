"""Compare the upstream oxipng command line against the manifest."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

    from scripts.upstream.cli_source import CliArgSpec, UpstreamCliSurface


def entry_flags(entry: Mapping[str, Any]) -> tuple[str, ...]:
    """Return a manifest entry's flags, sorted."""
    raw = entry.get("flags", [])
    return (
        tuple(sorted(str(flag) for flag in cast("list[object]", raw)))
        if isinstance(raw, list)
        else ()
    )


def section_flags(section: Mapping[str, Any]) -> set[str]:
    """Return every flag listed in a manifest section."""
    return {flag for entry in section.values() for flag in entry_flags(entry)}


def cli_section(manifest: Mapping[str, Any], name: str) -> dict[str, Any]:
    """Return the manifest's ``[cli.<name>]`` table, or an empty one."""
    cli = manifest.get("cli")
    section = cast("dict[str, Any]", cli).get(name) if isinstance(cli, dict) else None
    return cast("dict[str, Any]", section) if isinstance(section, dict) else {}


def _describe_exposed_mismatch(spec: CliArgSpec, entry: Mapping[str, Any]) -> list[str]:
    pairs = (
        ("flags", entry_flags(entry), spec.flags),
        ("positional", bool(entry.get("positional", False)), spec.positional),
        ("takes_value", bool(entry.get("takes_value", False)), spec.takes_value),
        ("values", tuple(str(v) for v in entry.get("values", [])), spec.values),
        ("value_range", entry.get("value_range"), spec.value_range),
    )
    return [f"{spec.arg_id}: {k} manifest={a} upstream={e}" for k, a, e in pairs if a != e]


def compare_cli_surface(
    cli_surface: UpstreamCliSurface, manifest: Mapping[str, Any]
) -> dict[str, Any]:
    """Compare parsed upstream src/cli.rs declarations against manifest [cli] tables."""
    if not isinstance(manifest.get("cli"), dict):
        raise TypeError("manifest requires a [cli] table")
    exposed, omitted = cli_section(manifest, "exposed"), cli_section(manifest, "omitted")
    up_args = cli_surface.args
    up_flags = {flag for spec in up_args.values() for flag in spec.flags}
    mismatched = [
        d
        for k in sorted(set(exposed) & set(up_args))
        for d in _describe_exposed_mismatch(up_args[k], exposed[k])
    ]
    stale = [
        k
        for k in sorted(omitted)
        if k not in up_args or entry_flags(omitted[k]) != up_args[k].flags
    ]
    removed = sorted(set(exposed) - set(up_args))
    colliding = sorted(section_flags(cli_section(manifest, "extensions")) & up_flags)
    absent_up = sorted(section_flags(cli_section(manifest, "absent")) & up_flags)
    return {
        "new_upstream_args": sorted(set(up_args) - set(exposed) - set(omitted)),
        "removed_exposed_args": removed,
        "mismatched_exposed_args": mismatched,
        "stale_omitted_args": stale,
        "colliding_extensions": colliding,
        "unexpected_upstream_absent_flags": absent_up,
        "blocking": bool(removed or mismatched or stale or colliding or absent_up),
    }
