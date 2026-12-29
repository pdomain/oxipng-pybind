"""Check the live oxipng-py command line against upstream and the manifest."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from scripts.upstream.cli_compare import (
    cli_section,
    compare_cli_surface,
    entry_flags,
    section_flags,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from scripts.upstream.cli_source import CliArgSpec, UpstreamCliSurface

BUILTIN_CLI_FLAGS = {("--help", "-h"): False, ("--version", "-V"): False}
UPSTREAM_STRIP_PRESETS = ("safe", "all")


@dataclass(frozen=True)
class LocalCliSurface:
    """Observed local oxipng-py CLI flags, values, and chunk presets."""

    positionals: tuple[str, ...]
    option_groups: dict[tuple[str, ...], bool]
    option_values: dict[str, tuple[str, ...]]
    option_ranges: dict[str, str]
    display_chunks: tuple[str, ...] = ()


def _check_arg_values(
    spec: CliArgSpec, local_cli: LocalCliSurface, ext_values: tuple[str, ...]
) -> list[str]:
    if not spec.flags:
        return []
    key = max(spec.flags, key=len)
    base = spec.values or (UPSTREAM_STRIP_PRESETS if ext_values and key == "--strip" else ())
    expected = tuple(sorted({*base, *ext_values})) if base else ()
    errs = (
        [f"value mismatch for {key}: expected={expected}"]
        if expected and tuple(sorted(local_cli.option_values.get(key, ()))) != expected
        else []
    )
    if spec.value_range is not None and local_cli.option_ranges.get(key) != spec.value_range:
        errs.append(f"range mismatch for {key}: expected={spec.value_range}")
    return errs


def _check_local_groups(local_cli: LocalCliSurface, manifest: Mapping[str, Any]) -> list[str]:
    exposed = cli_section(manifest, "exposed")
    entries = [e for e in exposed.values() if not e.get("positional")]
    entries.extend(cli_section(manifest, "extensions").values())
    expected = {
        **BUILTIN_CLI_FLAGS,
        **{entry_flags(e): bool(e.get("takes_value")) for e in entries},
    }
    pos = tuple(sorted(k for k, e in exposed.items() if e.get("positional")))
    actual = local_cli.option_groups
    errs = (
        [f"positional mismatch: expected={pos}"]
        if pos != tuple(sorted(local_cli.positionals))
        else []
    )
    errs.extend(f"missing local flag group: {g}" for g in sorted(set(expected) - set(actual)))
    errs.extend(f"undocumented local flag group: {g}" for g in sorted(set(actual) - set(expected)))
    errs.extend(
        f"takes_value mismatch: {g}"
        for g in sorted(set(expected) & set(actual))
        if actual[g] != expected[g]
    )
    return errs


def validate_local_cli(
    cli_surface: UpstreamCliSurface, local_cli: LocalCliSurface, manifest: Mapping[str, Any]
) -> list[str]:
    """Validate live oxipng-py CLI options against upstream src/cli.rs and manifest."""
    report = compare_cli_surface(cli_surface, manifest)
    errs = [
        f"{k}: {e}"
        for k, v in report.items()
        if isinstance(v, list)
        for e in cast("list[object]", v)
    ]
    errs.extend(_check_local_groups(local_cli, manifest))
    local_flags = {flag for group in local_cli.option_groups for flag in group}
    for sec in ("omitted", "absent"):
        errs.extend(
            f"{sec} CLI flag present locally: {f}"
            for f in sorted(section_flags(cli_section(manifest, sec)) & local_flags)
        )
    val_ext = cli_section(manifest, "value_extensions")
    for arg_id in sorted(set(cli_section(manifest, "exposed")) & set(cli_surface.args)):
        ext = tuple(str(v) for v in val_ext.get(arg_id, {}).get("values", []))
        errs.extend(_check_arg_values(cli_surface.args[arg_id], local_cli, ext))
    if cli_surface.display_chunks and local_cli.display_chunks != cli_surface.display_chunks:
        errs.append(f"display chunks mismatch: upstream={cli_surface.display_chunks}")
    return sorted(errs)
