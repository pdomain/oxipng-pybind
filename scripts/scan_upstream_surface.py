#!/usr/bin/env python3
# pyright: reportUnknownArgumentType=false, reportUnknownVariableType=false
"""Scan upstream oxipng Rust surface against the wrapper manifest."""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import tomlkit

from scripts.commands import run_streamed
from scripts.upstream.cli_compare import compare_cli_surface
from scripts.upstream.cli_source import parse_upstream_cli
from scripts.upstream.rustdoc import public_items_from_rustdoc_json
from scripts.upstream.surface_report import append_generated_docs, pr_body

if TYPE_CHECKING:
    from collections.abc import Sequence

    from scripts.upstream.rustdoc import UpstreamSurface

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_UPSTREAM = ROOT / ".cache/upstream/oxipng"
OUTPUT_DIR = ROOT / ".cache/upstream-surface"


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
    run_streamed(rustdoc_json_command(crate_dir), cwd=crate_dir)
    path = crate_dir / "target" / "doc" / f"{_crate_name(crate_dir)}.json"
    return cast("dict[str, object]", json.loads(path.read_text(encoding="utf-8")))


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
    """Load relevant upstream surface from rustdoc JSON and CLI source."""
    if not upstream.exists():
        raise FileNotFoundError(f"upstream checkout not found: {upstream}")
    cli = parse_upstream_cli(upstream)
    surface = public_items_from_rustdoc_json(load_rustdoc_json(upstream))
    for required in ("optimize", "optimize_from_memory"):
        if required not in surface.functions:
            raise ValueError(f"required function not found: {required}")
    return replace(surface, cli=cli)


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


def compare_surface(surface: UpstreamSurface, manifest: dict[str, Any]) -> dict[str, Any]:
    """Compare parsed upstream surface with the wrapper manifest."""
    if surface.cli is None:
        raise ValueError("upstream surface requires CLI declarations from src/cli.rs")
    cli_report = compare_cli_surface(surface.cli, manifest)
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
    return {
        "upstream_version": manifest.get("upstream_version"),
        "new_upstream_options": sorted(set(surface.options_fields) - known_options),
        "removed_exposed_options": sorted(exposed_options - set(surface.options_fields)),
        "missing_expected_functions": sorted(exposed_functions - set(surface.functions)),
        "manifest_options_not_found": sorted(known_options - set(surface.options_fields)),
        "enums": enum_report,
        "cli": cli_report,
        "blocking": bool(
            exposed_options - set(surface.options_fields)
            or exposed_functions - set(surface.functions)
            or any(item["removed_exposed_variants"] for item in enum_report.values())
            or cli_report["blocking"]
        ),
    }


def current_manifest_path(root: Path = ROOT) -> Path:
    """Return the manifest path for the pinned upstream version."""
    version = _pinned_upstream_version(root)
    return root / "docs/api-surface" / f"oxipng-{version}.toml"


def write_outputs(report: dict[str, Any], output_dir: Path = OUTPUT_DIR) -> None:
    """Write deterministic scan outputs."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "pr-body-section.md").write_text(pr_body(report), encoding="utf-8")


def _run_cli_check(upstream: Path | None, manifest_path: Path) -> int:
    crate_dir = upstream if upstream is not None else find_upstream_crate_dir()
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
