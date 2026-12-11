"""PNG chunk name validation and `--strip`/`--keep` parsers."""

from __future__ import annotations

import argparse

import oxipng

CHUNK_NAME_LENGTH = 4
STRIP_PRESETS: dict[str, oxipng.StripChunks] = {
    "none": oxipng.StripChunks.none,
    "safe": oxipng.StripChunks.safe,
    "all": oxipng.StripChunks.all,
}
DISPLAY_CHUNKS: tuple[str, ...] = ("cICP", "iCCP", "sRGB", "pHYs", "acTL", "fcTL", "fdAT")
FORBIDDEN_CHUNKS: frozenset[str] = frozenset({"IHDR", "IDAT", "tRNS", "PLTE", "IEND"})


def _validate_chunk_name(raw: str, forbidden_message: str) -> str:
    name = raw.strip()
    if len(name) != CHUNK_NAME_LENGTH or not name.isascii() or not name.isalpha():
        msg = f"invalid chunk name {raw!r}"
        raise argparse.ArgumentTypeError(msg)
    if name in FORBIDDEN_CHUNKS:
        msg = f"{name} {forbidden_message}"
        raise argparse.ArgumentTypeError(msg)
    return name


def parse_strip(value: str) -> tuple[oxipng.StripChunks | None, tuple[str, ...] | None]:
    """Parse a `--strip` preset or comma-separated list of chunk names."""
    if value in STRIP_PRESETS:
        return (STRIP_PRESETS[value], None)
    names: list[str] = []
    for raw in value.split(","):
        trimmed = raw.strip()
        if trimmed in STRIP_PRESETS:
            msg = "'none', 'safe', or 'all' presets for --strip should be used by themselves"
            raise argparse.ArgumentTypeError(msg)
        name = _validate_chunk_name(trimmed, "chunk is not allowed to be stripped")
        if name not in names:
            names.append(name)
    return (None, tuple(names))


def parse_keep(value: str) -> tuple[str, ...]:
    """Parse a `--keep` comma-separated chunk list (expanding `display`)."""
    names: list[str] = []
    keep_display = False
    for raw in value.split(","):
        trimmed = raw.strip()
        if trimmed == "display":
            keep_display = True
            continue
        name = _validate_chunk_name(
            trimmed, "chunk is controlled internally and may not be explicitly kept"
        )
        if name not in names:
            names.append(name)
    if keep_display:
        for chunk in DISPLAY_CHUNKS:
            if chunk not in names:
                names.append(chunk)
    return tuple(names)
