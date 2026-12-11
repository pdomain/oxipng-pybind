"""Value parsers and numeric constants for CLI flags."""

from __future__ import annotations

import argparse
import math
import re

import oxipng

MAX_LEVEL = 6
MAX_ZC_LEVEL = 12
MIN_ZI_ITERATIONS = 1
MAX_ZI_ITERATIONS = 255
MAX_FILTER_ID = 9
RANGE_PARTS = 2
MAX_TIMEOUT_SECONDS = float(1 << 64)

KIB = 1 << 10
MIB = 1 << 20
GIB = 1 << 30

LEVEL_VALUES: dict[str, int] = {
    "0": 0,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
    "max": MAX_LEVEL,
}
INTERLACE_VALUES: dict[str, oxipng.Interlacing] = {
    "off": oxipng.Interlacing.off,
    "on": oxipng.Interlacing.on,
    "keep": oxipng.Interlacing.keep,
    "0": oxipng.Interlacing.off,
    "1": oxipng.Interlacing.on,
}
BYTE_SIZE_PATTERN = re.compile(r"^\s*([0-9_]+(?:\.[0-9_]+)?)\s*([a-zA-Z]*)\s*$", re.ASCII)
SIZE_UNITS: dict[str, int] = {
    "": 1,
    "b": 1,
    "k": 1000,
    "kb": 1000,
    "m": 1000**2,
    "mb": 1000**2,
    "g": 1000**3,
    "gb": 1000**3,
    "t": 1000**4,
    "tb": 1000**4,
    "ki": KIB,
    "kib": KIB,
    "mi": MIB,
    "mib": MIB,
    "gi": GIB,
    "gib": GIB,
    "ti": 1 << 40,
    "tib": 1 << 40,
}


def _parse_ascii_int(value: str, low: int, high: int, label: str) -> int:
    if not (value.isascii() and value.isdigit()):
        msg = f"expected {label} ({low}-{high}), got {value!r}"
        raise argparse.ArgumentTypeError(msg)
    parsed = int(value)
    if not low <= parsed <= high:
        msg = f"expected {label} ({low}-{high}), got {value!r}"
        raise argparse.ArgumentTypeError(msg)
    return parsed


def parse_level(value: str) -> int:
    """Parse an optimization level flag (`0`-`6` or `max`)."""
    if value in LEVEL_VALUES:
        return LEVEL_VALUES[value]
    msg = f"expected 0-{MAX_LEVEL} or max, got {value!r}"
    raise argparse.ArgumentTypeError(msg)


def parse_zc_level(value: str) -> int:
    """Parse a libdeflater compression level (`0`-`12`)."""
    return _parse_ascii_int(value, 0, MAX_ZC_LEVEL, "compression level")


def parse_zi_iterations(value: str) -> int:
    """Parse a Zopfli iteration count (`1`-`255`)."""
    return _parse_ascii_int(value, MIN_ZI_ITERATIONS, MAX_ZI_ITERATIONS, "zopfli iterations")


def parse_timeout(value: str) -> float:
    """Parse a non-negative finite timeout in seconds."""
    try:
        seconds = float(value)
    except ValueError as exc:
        msg = f"expected a non-negative finite number of seconds, got {value!r}"
        raise argparse.ArgumentTypeError(msg) from exc
    if not math.isfinite(seconds) or seconds < 0.0 or seconds >= MAX_TIMEOUT_SECONDS:
        msg = f"expected a non-negative finite number of seconds, got {value!r}"
        raise argparse.ArgumentTypeError(msg)
    return seconds


def parse_byte_size(value: str) -> int:
    """Parse a byte size with optional SI or IEC unit suffix."""
    match = BYTE_SIZE_PATTERN.match(value)
    if match is None:
        msg = f"invalid byte size {value!r}"
        raise argparse.ArgumentTypeError(msg)
    number_text = match.group(1).replace("_", "")
    unit = match.group(2).lower()
    if not number_text or unit not in SIZE_UNITS:
        msg = f"invalid byte size {value!r}"
        raise argparse.ArgumentTypeError(msg)
    size = float(number_text) * SIZE_UNITS[unit]
    if not math.isfinite(size) or size < 0:
        msg = f"invalid byte size {value!r}"
        raise argparse.ArgumentTypeError(msg)
    return int(size)


def _parse_filter_digit(raw: str, full: str) -> str:
    if raw.isascii() and raw.isdigit() and str(int(raw)) == raw and int(raw) <= MAX_FILTER_ID:
        return raw
    msg = f"invalid filters {full!r}"
    raise argparse.ArgumentTypeError(msg)


def _parse_filter_range(value: str) -> tuple[str, ...]:
    parts = value.split("-")
    if len(parts) != RANGE_PARTS:
        msg = f"invalid filters {value!r}"
        raise argparse.ArgumentTypeError(msg)
    start = int(_parse_filter_digit(parts[0], value))
    end = int(_parse_filter_digit(parts[1], value))
    if start >= end:
        msg = f"invalid filters {value!r}"
        raise argparse.ArgumentTypeError(msg)
    return tuple(str(index) for index in range(start, end + 1))


def _parse_filter_list(value: str) -> tuple[str, ...]:
    seen: list[str] = []
    for item in value.split(","):
        digit = _parse_filter_digit(item, value)
        if digit in seen:
            msg = f"invalid filters {value!r}"
            raise argparse.ArgumentTypeError(msg)
        seen.append(digit)
    return tuple(seen)


def parse_filters(value: str) -> tuple[str, ...]:
    """Parse a filter selection (`0`-`9`, `A-B` range, or comma-separated list)."""
    if "-" in value:
        return _parse_filter_range(value)
    if "," in value:
        return _parse_filter_list(value)
    return (_parse_filter_digit(value, value),)
