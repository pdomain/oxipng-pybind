"""Parse the command line declared in upstream oxipng Rust source."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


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
