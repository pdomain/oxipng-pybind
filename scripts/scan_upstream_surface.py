#!/usr/bin/env python3
# pyright: reportUnknownArgumentType=false, reportUnknownVariableType=false
"""Scan upstream oxipng Rust surface against the wrapper manifest."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

import tomlkit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_UPSTREAM = ROOT / ".cache/upstream/oxipng"
OUTPUT_DIR = ROOT / ".cache/upstream-surface"
BUILTIN_CLI_FLAGS = {("--help", "-h"): False, ("--version", "-V"): False}
UPSTREAM_STRIP_PRESETS = ("safe", "all")


@dataclass(frozen=True)
class CliArgSpec:
    """Parsed upstream CLI argument definition."""

    arg_id: str
    flags: tuple[str, ...]
    takes_value: bool
    positional: bool = False
    values: tuple[str, ...] = ()
    value_range: str | None = None


@dataclass(frozen=True)
class UpstreamCliSurface:
    """Relevant upstream CLI declarations from src/cli.rs."""

    args: dict[str, CliArgSpec]
    display_chunks: tuple[str, ...] = ()


@dataclass(frozen=True)
class LocalCliSurface:
    """Observed local oxipng-py CLI flags, values, and chunk presets."""

    positionals: tuple[str, ...]
    option_groups: dict[tuple[str, ...], bool]
    option_values: dict[str, tuple[str, ...]]
    option_ranges: dict[str, str]
    display_chunks: tuple[str, ...] = ()


@dataclass(frozen=True)
class UpstreamSurface:
    """Relevant upstream declarations."""

    options_fields: list[str]
    enums: dict[str, list[str]]
    functions: list[str]
    types: list[str] = field(default_factory=list)
    constants: list[str] = field(default_factory=list)
    cli: UpstreamCliSurface | None = None


def _crate_name(crate_dir: Path) -> str:
    cargo = cast(
        "dict[str, Any]", tomlkit.parse((crate_dir / "Cargo.toml").read_text(encoding="utf-8"))
    )
    package = cargo.get("package", {})
    if not isinstance(package, dict):
        raise TypeError(f"package metadata not found: {crate_dir / 'Cargo.toml'}")
    return str(package["name"]).replace("-", "_")


def rustdoc_json_command(crate_dir: Path) -> list[str]:
    """Build the rustdoc JSON command for an upstream crate."""
    return [
        "rustup",
        "run",
        "nightly",
        "cargo",
        "rustdoc",
        "--lib",
        "--manifest-path",
        str(crate_dir / "Cargo.toml"),
        "--",
        "-Z",
        "unstable-options",
        "--output-format=json",
    ]


def load_rustdoc_json(crate_dir: Path) -> dict[str, object]:
    """Generate and load upstream rustdoc JSON."""
    subprocess.run(rustdoc_json_command(crate_dir), cwd=crate_dir, check=True)  # noqa: S603 - fixed rustdoc command with crate path argument.
    path = crate_dir / "target" / "doc" / f"{_crate_name(crate_dir)}.json"
    return cast("dict[str, object]", json.loads(path.read_text(encoding="utf-8")))


def _index(document: Mapping[str, object]) -> Mapping[str, object]:
    index = document.get("index")
    if not isinstance(index, Mapping):
        raise TypeError("rustdoc JSON index not found")
    return cast("Mapping[str, object]", index)


def _item_mapping(index: Mapping[str, object], item_id: object) -> Mapping[str, object] | None:
    item = index.get(str(item_id))
    return cast("Mapping[str, object]", item) if isinstance(item, Mapping) else None


def _inner(item: Mapping[str, object]) -> Mapping[str, object]:
    inner = item.get("inner")
    return cast("Mapping[str, object]", inner) if isinstance(inner, Mapping) else {}


def _name(item: Mapping[str, object]) -> str | None:
    name = item.get("name")
    return name if isinstance(name, str) else None


def _is_public(item: Mapping[str, object]) -> bool:
    return item.get("visibility") == "public"


def _item_id_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str | int)]


def _public_struct_fields(
    index: Mapping[str, object], struct_item: Mapping[str, object]
) -> list[str]:
    struct = _inner(struct_item).get("struct")
    if not isinstance(struct, Mapping):
        return []
    struct = cast("Mapping[str, object]", struct)
    kind = struct.get("kind")
    if not isinstance(kind, Mapping):
        return []
    kind = cast("Mapping[str, object]", kind)
    plain = kind.get("plain")
    if not isinstance(plain, Mapping):
        return []
    plain = cast("Mapping[str, object]", plain)
    fields = _item_id_list(plain.get("fields"))
    names: list[str] = []
    for field_id in fields:
        field_item = _item_mapping(index, field_id)
        if field_item is None or not _is_public(field_item):
            continue
        name = _name(field_item)
        if name is not None:
            names.append(name)
    return sorted(names)


def _enum_variants(index: Mapping[str, object], enum_item: Mapping[str, object]) -> list[str]:
    enum = _inner(enum_item).get("enum")
    if not isinstance(enum, Mapping):
        return []
    enum = cast("Mapping[str, object]", enum)
    names: list[str] = []
    for variant_id in _item_id_list(enum.get("variants")):
        variant_item = _item_mapping(index, variant_id)
        if variant_item is None:
            continue
        name = _name(variant_item)
        if name is not None:
            names.append(name)
    return names


def public_items_from_rustdoc_json(document: Mapping[str, object]) -> UpstreamSurface:
    """Extract public surface from rustdoc JSON metadata."""
    index = _index(document)
    functions: list[str] = []
    types: list[str] = []
    constants: list[str] = []
    enums: dict[str, list[str]] = {}
    options_fields: list[str] = []

    for item in index.values():
        if not isinstance(item, Mapping) or not _is_public(item):
            continue
        name = _name(item)
        if name is None:
            continue
        inner = _inner(item)
        if "function" in inner:
            functions.append(name)
        elif "struct" in inner:
            types.append(name)
            if name == "Options":
                options_fields = _public_struct_fields(index, item)
        elif "enum" in inner:
            types.append(name)
            enums[name] = _enum_variants(index, item)
        elif "union" in inner or "trait" in inner or "type_alias" in inner:
            types.append(name)
        elif "constant" in inner or "static" in inner:
            constants.append(name)

    return UpstreamSurface(
        options_fields=sorted(options_fields),
        enums={name: enums[name] for name in sorted(enums)},
        functions=sorted(functions),
        types=sorted(types),
        constants=sorted(constants),
    )


_RUST_NON_CODE = re.compile(r'//[^\n]*|"(?:\\[\s\S]|[^"\\])*"')
_HELP_CALL = re.compile(r"\.(?:long_)?help\(")


def _matching_paren(masked: str, open_idx: int) -> int:
    depth = 0
    for idx in range(open_idx, len(masked)):
        depth += (masked[idx] == "(") - (masked[idx] == ")")
        if depth == 0:
            return idx
    raise ValueError("unbalanced parentheses in cli.rs")


def _strip_help_calls(source: str) -> tuple[str, str]:
    cleaned = source
    masked = _RUST_NON_CODE.sub(lambda m: " " * len(m.group(0)), cleaned)
    while (match := _HELP_CALL.search(masked)) is not None:
        end_idx = _matching_paren(masked, match.end() - 1)
        cleaned = cleaned[: match.start()] + cleaned[end_idx + 1 :]
        masked = masked[: match.start()] + masked[end_idx + 1 :]
    return cleaned, masked


def _extract_cli_flags(block: str) -> tuple[str, ...]:
    s_grp = " ".join(re.findall(r"short_aliases\(\s*\[([^\]]+)\]\s*\)", block))
    l_grp = " ".join(re.findall(r"aliases\(\s*\[([^\]]+)\]\s*\)", block))
    shorts = re.findall(r"short(?:_alias)?\(\s*'([^']+)'\s*\)", block) + re.findall(
        r"'([^']+)'", s_grp
    )
    longs = re.findall(r'(?:long|alias)\(\s*"([^"]+)"\s*\)', block) + re.findall(
        r'"([^"]+)"', l_grp
    )
    return tuple(sorted({*(f"-{f}" for f in shorts), *(f"--{f}" for f in longs)}))


def _parse_arg_block(block: str) -> CliArgSpec | None:
    id_match = re.search(r'Arg::new\(\s*"([^"]+)"\s*\)', block)
    if id_match is None:
        return None
    flags = _extract_cli_flags(block)
    no_val = re.search(r"\.action\(\s*ArgAction::(?:SetTrue|SetFalse|Count)\s*\)", block)
    val_m = re.search(r"\.value_parser\(\s*\[([^\]]+)\]\s*\)", block)
    rng_m = re.search(r"\.value_parser\(\s*(\d+\.\.=\d+)\s*\)", block)
    vals = tuple(re.findall(r'"([^"]+)"', val_m.group(1))) if val_m else ()
    return CliArgSpec(
        id_match.group(1), flags, no_val is None, not flags, vals, rng_m.group(1) if rng_m else None
    )


def parse_cli_rs(source: str, display_chunks_source: str | None = None) -> UpstreamCliSurface:
    """Parse Clap argument definitions from upstream oxipng src/cli.rs."""
    cleaned, masked = _strip_help_calls(source)
    parsed: dict[str, CliArgSpec] = {}
    for match in re.finditer(r"\.arg\s*\(", masked):
        spec = _parse_arg_block(cleaned[match.end() : _matching_paren(masked, match.end() - 1)])
        if spec is not None:
            parsed[spec.arg_id] = spec
    if not parsed:
        raise ValueError("no CLI arguments found in cli.rs")
    chunks = tuple(re.findall(r'\*b"([A-Za-z]{4})"', display_chunks_source or ""))
    return UpstreamCliSurface({k: parsed[k] for k in sorted(parsed)}, chunks)


def parse_upstream_cli(crate_dir: Path) -> UpstreamCliSurface:
    """Load upstream CLI declarations from a crate checkout or Cargo registry dir."""
    cli_path = crate_dir / "src" / "cli.rs"
    if not cli_path.is_file():
        raise FileNotFoundError(f"upstream cli.rs not found: {cli_path}")
    chunks_path = crate_dir / "src" / "display_chunks.rs"
    chunks_src = chunks_path.read_text(encoding="utf-8") if chunks_path.is_file() else None
    return parse_cli_rs(cli_path.read_text(encoding="utf-8"), chunks_src)


def _pinned_upstream_version(root: Path = ROOT) -> str:
    cargo = cast("dict[str, Any]", tomlkit.parse((root / "Cargo.toml").read_text(encoding="utf-8")))
    return str(cargo["dependencies"]["oxi"]["version"]).lstrip("=")


def find_upstream_crate_dir(root: Path = ROOT, cargo_home: Path | None = None) -> Path:
    """Locate the unpacked upstream oxipng crate matching Cargo.toml in the Cargo registry."""
    version = _pinned_upstream_version(root)
    base = cargo_home or Path(os.environ.get("CARGO_HOME") or (Path.home() / ".cargo"))
    matches = sorted(
        p.parent.parent for p in (base / "registry/src").glob(f"*/oxipng-{version}/src/cli.rs")
    )
    if not matches:
        raise FileNotFoundError(f"oxipng {version} src/cli.rs not found under {base}/registry/src")
    return matches[0]


def parse_upstream_surface(upstream: Path) -> UpstreamSurface:
    """Load relevant upstream surface from rustdoc JSON."""
    if not upstream.exists():
        raise FileNotFoundError(f"upstream checkout not found: {upstream}")
    surface = public_items_from_rustdoc_json(load_rustdoc_json(upstream))
    for required in ("optimize", "optimize_from_memory"):
        if required not in surface.functions:
            raise ValueError(f"required function not found: {required}")
    if (upstream / "src" / "cli.rs").is_file():
        return replace(surface, cli=parse_upstream_cli(upstream))
    return surface


def _table_keys(table: object) -> set[str]:
    return set(table.keys()) if isinstance(table, dict) else set()


def _mapped_regex_values(table: object, pattern: str) -> set[str]:
    if not isinstance(table, dict):
        return set()
    return {m.group(1) for v in table.values() if (m := re.search(pattern, str(v))) is not None}


def _mapped_upstream_variants(table: object) -> set[str]:
    return _mapped_regex_values(table, r"::([A-Z][A-Za-z0-9_]*)")


def _mapped_option_fields(table: object) -> set[str]:
    return _mapped_regex_values(table, r"Options\.([A-Za-z_][A-Za-z0-9_]*)")


def load_manifest(path: Path) -> dict[str, Any]:
    """Load a TOML manifest."""
    return cast("dict[str, Any]", tomlkit.parse(path.read_text(encoding="utf-8")))


def _entry_flags(entry: Mapping[str, Any]) -> tuple[str, ...]:
    raw = entry.get("flags", [])
    return tuple(sorted(str(flag) for flag in raw)) if isinstance(raw, list) else ()


def _section_flags(section: Mapping[str, Any]) -> set[str]:
    return {flag for entry in section.values() for flag in _entry_flags(entry)}


def _cli_section(manifest: Mapping[str, Any], name: str) -> dict[str, Any]:
    cli = manifest.get("cli")
    section = cast("dict[str, Any]", cli).get(name) if isinstance(cli, dict) else None
    return cast("dict[str, Any]", section) if isinstance(section, dict) else {}


def _describe_exposed_mismatch(spec: CliArgSpec, entry: Mapping[str, Any]) -> list[str]:
    pairs = (
        ("flags", _entry_flags(entry), spec.flags),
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
    exposed, omitted = _cli_section(manifest, "exposed"), _cli_section(manifest, "omitted")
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
        if k not in up_args or _entry_flags(omitted[k]) != up_args[k].flags
    ]
    removed = sorted(set(exposed) - set(up_args))
    colliding = sorted(_section_flags(_cli_section(manifest, "extensions")) & up_flags)
    absent_up = sorted(_section_flags(_cli_section(manifest, "absent")) & up_flags)
    return {
        "new_upstream_args": sorted(set(up_args) - set(exposed) - set(omitted)),
        "removed_exposed_args": removed,
        "mismatched_exposed_args": mismatched,
        "stale_omitted_args": stale,
        "colliding_extensions": colliding,
        "unexpected_upstream_absent_flags": absent_up,
        "blocking": bool(removed or mismatched or stale or colliding or absent_up),
    }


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
    exposed = _cli_section(manifest, "exposed")
    entries = [e for e in exposed.values() if not e.get("positional")]
    entries.extend(_cli_section(manifest, "extensions").values())
    expected = {
        **BUILTIN_CLI_FLAGS,
        **{_entry_flags(e): bool(e.get("takes_value")) for e in entries},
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
    errs = [f"{k}: {e}" for k, v in report.items() if isinstance(v, list) for e in v]
    errs.extend(_check_local_groups(local_cli, manifest))
    local_flags = {flag for group in local_cli.option_groups for flag in group}
    for sec in ("omitted", "absent"):
        errs.extend(
            f"{sec} CLI flag present locally: {f}"
            for f in sorted(_section_flags(_cli_section(manifest, sec)) & local_flags)
        )
    val_ext = _cli_section(manifest, "value_extensions")
    for arg_id in sorted(set(_cli_section(manifest, "exposed")) & set(cli_surface.args)):
        ext = tuple(str(v) for v in val_ext.get(arg_id, {}).get("values", []))
        errs.extend(_check_arg_values(cli_surface.args[arg_id], local_cli, ext))
    if cli_surface.display_chunks and local_cli.display_chunks != cli_surface.display_chunks:
        errs.append(f"display chunks mismatch: upstream={cli_surface.display_chunks}")
    return sorted(errs)


def compare_surface(surface: UpstreamSurface, manifest: dict[str, Any]) -> dict[str, Any]:
    """Compare parsed upstream surface with the wrapper manifest."""
    exposed_options = _mapped_option_fields(manifest.get("options", {}).get("exposed", {}))
    unexposed_options = _table_keys(manifest.get("options", {}).get("unexposed", {}))
    known_options = exposed_options | unexposed_options

    enum_report: dict[str, dict[str, list[str]]] = {}
    manifest_enums = manifest.get("enums", {})
    for enum_name, upstream_variants in surface.enums.items():
        manifest_enum = manifest_enums.get(enum_name, {})
        exposed = _mapped_upstream_variants(manifest_enum.get("exposed", {}))
        unexposed = _table_keys(manifest_enum.get("unexposed", {}))
        known = exposed | unexposed
        enum_report[enum_name] = {
            "new_upstream_variants": sorted(set(upstream_variants) - known),
            "removed_exposed_variants": sorted(exposed - set(upstream_variants)),
            "manifest_entries_not_found": sorted(known - set(upstream_variants)),
        }

    exposed_functions = set(manifest.get("functions", {}).get("exposed", []))
    cli_report = (
        compare_cli_surface(surface.cli, manifest)
        if surface.cli is not None and "cli" in manifest
        else None
    )
    report: dict[str, Any] = {
        "upstream_version": manifest.get("upstream_version"),
        "new_upstream_options": sorted(set(surface.options_fields) - known_options),
        "removed_exposed_options": sorted(exposed_options - set(surface.options_fields)),
        "missing_expected_functions": sorted(exposed_functions - set(surface.functions)),
        "manifest_options_not_found": sorted(known_options - set(surface.options_fields)),
        "enums": enum_report,
        "blocking": bool(
            exposed_options - set(surface.options_fields)
            or exposed_functions - set(surface.functions)
            or any(item["removed_exposed_variants"] for item in enum_report.values())
            or (cli_report is not None and cli_report["blocking"])
        ),
    }
    if cli_report is not None:
        report["cli"] = cli_report
    return report


def current_manifest_path(root: Path = ROOT) -> Path:
    """Return the manifest path for the pinned upstream version."""
    version = _pinned_upstream_version(root)
    return root / "docs/api-surface" / f"oxipng-{version}.toml"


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
    return [str(arg) for arg in raw_args] if isinstance(raw_args, list) else []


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

    changelog = root / "CHANGELOG.md"
    if changelog.exists():
        text = changelog.read_text(encoding="utf-8")
        marker = "## Release Notes\n"
        note = f"- Documented new unexposed upstream surface for oxipng {version}.\n"
        if marker in text and note not in text:
            text = text.replace(marker, marker + "\n" + note, 1)
            changelog.write_text(text, encoding="utf-8")


def write_outputs(report: dict[str, Any], output_dir: Path = OUTPUT_DIR) -> None:
    """Write deterministic scan outputs."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "pr-body-section.md").write_text(pr_body(report), encoding="utf-8")


def _run_cli_check(upstream: Path | None, manifest_path: Path) -> int:
    crate_dir = upstream if upstream and upstream.exists() else find_upstream_crate_dir()
    cli_report = compare_cli_surface(parse_upstream_cli(crate_dir), load_manifest(manifest_path))
    if cli_report["blocking"] or cli_report["new_upstream_args"]:
        print(json.dumps(cli_report, indent=2, sort_keys=True))
        return 1
    print(f"CLI surface manifest matches {crate_dir / 'src/cli.rs'}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the upstream surface scanner."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, default=None)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--update-docs", action="store_true")
    parser.add_argument("--check-cli", action="store_true")
    args = parser.parse_args(argv)

    manifest_path = args.manifest or current_manifest_path()
    if args.check_cli:
        return _run_cli_check(args.upstream, manifest_path)

    surface = parse_upstream_surface(args.upstream or DEFAULT_UPSTREAM)
    report = compare_surface(surface, load_manifest(manifest_path))
    write_outputs(report)
    if args.update_docs:
        append_generated_docs(report)
    return 1 if report["blocking"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
