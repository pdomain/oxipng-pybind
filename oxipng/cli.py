"""Command-line entry point for optimizing PNG files.

Flags track upstream Rust `oxipng` 10.2.1 as far as `oxipng-pybind` bindings
support.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import re
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

import oxipng

if TYPE_CHECKING:
    from collections.abc import Sequence

PROG_NAME = "oxipng-py"
DISTRIBUTION_NAME = "oxipng-pybind"
MAX_LEVEL = 6
MAX_ZC_LEVEL = 12
MIN_ZI_ITERATIONS = 1
MAX_ZI_ITERATIONS = 255
MAX_FILTER_ID = 9
CHUNK_NAME_LENGTH = 4
RANGE_PARTS = 2
MAX_TIMEOUT_SECONDS = float(1 << 64)
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_FILES = 3

KIB = 1 << 10
MIB = 1 << 20
GIB = 1 << 30
THREE_SF_LOW = 9.995
THREE_SF_HIGH = 99.95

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
STRIP_PRESETS: dict[str, oxipng.StripChunks] = {
    "none": oxipng.StripChunks.none,
    "safe": oxipng.StripChunks.safe,
    "all": oxipng.StripChunks.all,
}
DISPLAY_CHUNKS: tuple[str, ...] = ("cICP", "iCCP", "sRGB", "pHYs", "acTL", "fcTL", "fdAT")
FORBIDDEN_CHUNKS: frozenset[str] = frozenset({"IHDR", "IDAT", "tRNS", "PLTE", "IEND"})
PNG_EXTENSIONS: frozenset[str] = frozenset({".png", ".apng"})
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


@dataclass(frozen=True)
class CliOptions:
    """Parsed command-line options for optimizing PNG files."""

    files: tuple[str, ...]
    level: int
    recursive: bool
    out: str | None
    out_dir: str | None
    stdout: bool
    dry_run: bool
    preserve: bool
    backup: bool
    strip_mode: oxipng.StripChunks | None
    strip_chunks: tuple[str, ...] | None
    keep_chunks: tuple[str, ...] | None
    interlace: oxipng.Interlacing
    filters: tuple[str, ...] | None
    alpha: bool
    scale_16: bool
    zopfli: bool
    zopfli_iterations: int | None
    compression: int | None
    no_bit_reduction: bool
    no_color_reduction: bool
    no_palette_reduction: bool
    no_grayscale_reduction: bool
    no_recoding: bool
    fast: bool
    fix: bool
    force: bool
    timeout: float | None
    max_raw_size: int | None
    verbose: int
    quiet: bool
    json_output: bool
    sequential: bool


@dataclass(frozen=True)
class FileTarget:
    """One resolved input/output target pair."""

    input_path: Path | None
    output_path: Path | None
    to_stdout: bool
    label: str


@dataclass(frozen=True)
class TargetOutcome:
    """Result for one optimization target."""

    target: FileTarget
    in_size: int | None
    out_size: int | None
    error: str | None


def _package_version() -> str:
    try:
        return metadata.version(DISTRIBUTION_NAME)
    except metadata.PackageNotFoundError:
        return "unknown"


def _parse_ascii_int(value: str, low: int, high: int, label: str) -> int:
    if not value or not value.isascii() or not value.isdigit():
        msg = f"expected {label} ({low}-{high}), got {value!r}"
        raise argparse.ArgumentTypeError(msg)
    parsed = int(value)
    if parsed < low or parsed > high:
        msg = f"expected {label} ({low}-{high}), got {value!r}"
        raise argparse.ArgumentTypeError(msg)
    return parsed


def _level(value: str) -> int:
    if value in LEVEL_VALUES:
        return LEVEL_VALUES[value]
    msg = f"expected 0-{MAX_LEVEL} or max, got {value!r}"
    raise argparse.ArgumentTypeError(msg)


def _zc_level(value: str) -> int:
    return _parse_ascii_int(value, 0, MAX_ZC_LEVEL, "compression level")


def _zi_iterations(value: str) -> int:
    return _parse_ascii_int(value, MIN_ZI_ITERATIONS, MAX_ZI_ITERATIONS, "zopfli iterations")


def _timeout(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as exc:
        msg = f"expected a non-negative finite number of seconds, got {value!r}"
        raise argparse.ArgumentTypeError(msg) from exc
    if not math.isfinite(seconds) or seconds < 0.0 or seconds >= MAX_TIMEOUT_SECONDS:
        msg = f"expected a non-negative finite number of seconds, got {value!r}"
        raise argparse.ArgumentTypeError(msg)
    return seconds


def _parse_byte_size(value: str) -> int:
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


def _parse_filters(value: str) -> tuple[str, ...]:
    if "-" in value:
        return _parse_filter_range(value)
    if "," in value:
        return _parse_filter_list(value)
    return (_parse_filter_digit(value, value),)


def _validate_chunk_name(raw: str, forbidden_message: str) -> str:
    name = raw.strip()
    if len(name) != CHUNK_NAME_LENGTH or not name.isascii() or not name.isalpha():
        msg = f"invalid chunk name {raw!r}"
        raise argparse.ArgumentTypeError(msg)
    if name in FORBIDDEN_CHUNKS:
        msg = f"{name} {forbidden_message}"
        raise argparse.ArgumentTypeError(msg)
    return name


def _parse_strip(value: str) -> tuple[oxipng.StripChunks | None, tuple[str, ...] | None]:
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


def _parse_keep(value: str) -> tuple[str, ...]:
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


def _add_output_arguments(parser: argparse.ArgumentParser) -> None:
    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument(
        "--out", metavar="FILE", help="write output file to FILE instead of in place"
    )
    output_group.add_argument(
        "--dir", dest="out_dir", metavar="DIRECTORY", help="write output file(s) to DIRECTORY"
    )
    output_group.add_argument(
        "--stdout", action="store_true", help="write optimized PNG bytes to stdout"
    )
    parser.add_argument(
        "-d", "--dry-run", action="store_true", help="do not write files, only show results"
    )
    parser.add_argument("-p", "--preserve", action="store_true", help="keep file attributes")
    parser.add_argument(
        "--backup", action="store_true", help="save .bak copy before modifying files"
    )


def _add_metadata_and_transform_arguments(parser: argparse.ArgumentParser) -> None:
    strip_group = parser.add_mutually_exclusive_group()
    strip_group.add_argument(
        "-s", dest="strip_safe", action="store_true", help="same as --strip safe"
    )
    strip_group.add_argument(
        "--strip",
        type=_parse_strip,
        metavar="MODE",
        help="strip metadata: none, safe, all, or comma-separated chunk names",
    )
    strip_group.add_argument(
        "--keep",
        type=_parse_keep,
        metavar="LIST",
        help="strip all metadata except comma-separated chunk names (supports 'display')",
    )
    parser.add_argument(
        "-i",
        "--interlace",
        choices=list(INTERLACE_VALUES),
        default=None,
        help="off/0 = off, on/1 = on, keep = unchanged (default: off, or keep with --nx)",
    )
    parser.add_argument("-a", "--alpha", action="store_true", help="optimize transparent pixels")
    parser.add_argument(
        "--scale16", action="store_true", help="forcibly reduce 16-bit images to 8-bit"
    )
    parser.add_argument(
        "-f",
        "--filters",
        type=_parse_filters,
        metavar="LIST",
        help="filters to try: 0-9, range A-B, or comma-separated list",
    )
    parser.add_argument("--fast", action="store_true", help="use fast filter evaluation")
    parser.add_argument("--nb", dest="no_bit_reduction", action="store_true", help="keep bit depth")
    parser.add_argument(
        "--nc", dest="no_color_reduction", action="store_true", help="keep color type"
    )
    parser.add_argument(
        "--np", dest="no_palette_reduction", action="store_true", help="keep palette"
    )
    parser.add_argument(
        "--ng", dest="no_grayscale_reduction", action="store_true", help="keep grayscale mode"
    )
    parser.add_argument(
        "--nx", dest="no_reductions", action="store_true", help="do not perform reductions"
    )
    parser.add_argument(
        "--nz", dest="no_recoding", action="store_true", help="do not recompress IDAT unless needed"
    )


def _add_compression_and_logging_arguments(parser: argparse.ArgumentParser) -> None:
    deflate_group = parser.add_mutually_exclusive_group()
    deflate_group.add_argument(
        "-z", "-Z", "--zopfli", action="store_true", help="use slower Zopfli compression"
    )
    deflate_group.add_argument(
        "--zc",
        dest="compression",
        type=_zc_level,
        metavar="LEVEL",
        help="libdeflater compression level (0-12)",
    )
    parser.add_argument(
        "--zi",
        dest="zopfli_iterations",
        type=_zi_iterations,
        metavar="ITERATIONS",
        help="Zopfli iterations (1-255; requires -z/--zopfli)",
    )
    parser.add_argument("--fix", action="store_true", help="try to fix PNG decode errors")
    parser.add_argument("--force", action="store_true", help="write output even if larger")
    parser.add_argument("--timeout", type=_timeout, metavar="SECONDS", help="per-file time limit")
    parser.add_argument(
        "--max-raw-size",
        dest="max_raw_size",
        type=_parse_byte_size,
        metavar="BYTES",
        help="skip images exceeding this decompressed byte size (supports k/MB/MiB suffixes)",
    )
    parser.add_argument(
        "--sequential", action="store_true", help="process multiple files sequentially"
    )
    verbosity_group = parser.add_mutually_exclusive_group()
    verbosity_group.add_argument(
        "-v", "--verbose", action="count", default=0, help="show per-file output"
    )
    verbosity_group.add_argument(
        "-q", "--quiet", action="store_true", help="suppress summary output"
    )
    parser.add_argument("-j", "--json", dest="json_output", action="store_true", help="print JSON")


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the `oxipng-py` command."""
    parser = argparse.ArgumentParser(
        prog=PROG_NAME,
        description="Optimize PNG files using oxipng.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {_package_version()}",
    )
    parser.add_argument(
        "files", nargs="+", metavar="FILE", help="PNG files to optimize (use '-' for stdin)"
    )
    parser.add_argument(
        "-o", "--opt", type=_level, default=2, metavar="LEVEL", help="0-6 or max (default: 2)"
    )
    parser.add_argument(
        "-r", "--recursive", action="store_true", help="recurse into input directories"
    )
    _add_output_arguments(parser)
    _add_metadata_and_transform_arguments(parser)
    _add_compression_and_logging_arguments(parser)
    return parser


def _stdin_conflict_error(options: CliOptions) -> str | None:
    using_stdin = options.files == ("-",)
    if not using_stdin:
        return None
    if options.out_dir is not None:
        return "cannot use --dir when reading from stdin"
    if options.backup:
        return "cannot use --backup when reading from stdin"
    if options.out is None and not options.dry_run and options.json_output:
        return "cannot use --json when writing to stdout"
    return None


def _output_conflict_error(options: CliOptions) -> str | None:
    if options.out is not None and len(options.files) > 1:
        return "--out needs exactly one input file"
    if options.stdout and len(options.files) > 1:
        return "--stdout needs exactly one input file"
    if options.stdout and options.json_output:
        return "cannot use --json when writing to stdout"
    if options.backup and (options.stdout or options.dry_run):
        return "cannot use --backup with --stdout or --dry-run"
    return None


def _validate_cross_arguments(
    parser: argparse.ArgumentParser,
    options: CliOptions,
) -> None:
    if options.zopfli_iterations is not None and not options.zopfli:
        parser.error("--zi requires -z/--zopfli")
    error = _stdin_conflict_error(options) or _output_conflict_error(options)
    if error is not None:
        parser.error(error)


def parse_options(argv: Sequence[str] | None = None) -> CliOptions:
    """Parse command-line arguments into typed CLI options."""
    parser = build_parser()
    args = parser.parse_args(argv)

    strip_mode: oxipng.StripChunks | None = None
    strip_chunks: tuple[str, ...] | None = None
    if args.strip_safe:
        strip_mode = oxipng.StripChunks.safe
    elif args.strip is not None:
        strip_mode, strip_chunks = args.strip

    no_reductions = bool(args.no_reductions)
    interlace_name: str = (
        str(args.interlace) if args.interlace is not None else ("keep" if no_reductions else "off")
    )

    options = CliOptions(
        files=tuple(str(path) for path in args.files),
        level=int(args.opt),
        recursive=bool(args.recursive),
        out=args.out,
        out_dir=args.out_dir,
        stdout=bool(args.stdout),
        dry_run=bool(args.dry_run),
        preserve=bool(args.preserve),
        backup=bool(args.backup),
        strip_mode=strip_mode,
        strip_chunks=strip_chunks,
        keep_chunks=args.keep,
        interlace=INTERLACE_VALUES[interlace_name],
        filters=args.filters,
        alpha=bool(args.alpha),
        scale_16=bool(args.scale16),
        zopfli=bool(args.zopfli),
        zopfli_iterations=args.zopfli_iterations,
        compression=args.compression,
        no_bit_reduction=no_reductions or bool(args.no_bit_reduction),
        no_color_reduction=no_reductions or bool(args.no_color_reduction),
        no_palette_reduction=no_reductions or bool(args.no_palette_reduction),
        no_grayscale_reduction=no_reductions or bool(args.no_grayscale_reduction),
        no_recoding=bool(args.no_recoding),
        fast=bool(args.fast),
        fix=bool(args.fix),
        force=bool(args.force),
        timeout=args.timeout,
        max_raw_size=args.max_raw_size,
        verbose=int(args.verbose),
        quiet=bool(args.quiet),
        json_output=bool(args.json_output),
        sequential=bool(args.sequential),
    )
    _validate_cross_arguments(parser, options)
    return options


def _expand_inputs(raw_files: tuple[str, ...]) -> list[str]:
    if sys.platform != "win32":
        return list(raw_files)
    expanded: list[str] = []
    for raw in raw_files:
        matches = glob.glob(raw)
        expanded.extend(sorted(matches) if matches else [raw])
    return expanded


def _collect_dir_pngs(directory: Path) -> list[Path]:
    collected: list[Path] = []
    for entry in sorted(directory.iterdir()):
        if entry.is_dir():
            collected.extend(_collect_dir_pngs(entry))
        elif entry.suffix.lower() in PNG_EXTENSIONS:
            collected.append(entry)
    return collected


def _build_file_target(path: Path, options: CliOptions, out_dir: Path | None) -> FileTarget:
    if options.dry_run:
        return FileTarget(input_path=path, output_path=None, to_stdout=False, label=str(path))
    if options.stdout:
        return FileTarget(input_path=path, output_path=None, to_stdout=True, label=str(path))
    if out_dir is not None:
        return FileTarget(
            input_path=path,
            output_path=out_dir / path.name,
            to_stdout=False,
            label=str(path),
        )
    output_path = Path(options.out) if options.out is not None else None
    return FileTarget(input_path=path, output_path=output_path, to_stdout=False, label=str(path))


def _collect_targets(
    options: CliOptions,
    out_dir: Path | None,
) -> tuple[list[FileTarget], list[TargetOutcome]]:
    if len(options.files) == 1 and options.files[0] == "-":
        output_path = Path(options.out) if options.out is not None and not options.dry_run else None
        to_stdout = not options.dry_run and output_path is None
        return ([FileTarget(None, output_path, to_stdout, "stdin")], [])

    targets: list[FileTarget] = []
    pre_errors: list[TargetOutcome] = []
    for raw in _expand_inputs(options.files):
        path = Path(raw)
        if path.is_dir():
            if not options.recursive:
                message = "is a directory (use -r/--recursive to recurse)"
                sys.stderr.write(f"{PROG_NAME}: {raw}: {message}\n")
                pre_errors.append(
                    TargetOutcome(FileTarget(path, None, False, raw), None, None, message)
                )
                continue
            try:
                files = _collect_dir_pngs(path)
            except OSError as exc:
                sys.stderr.write(f"{PROG_NAME}: {raw}: {exc}\n")
                pre_errors.append(
                    TargetOutcome(FileTarget(path, None, False, raw), None, None, str(exc))
                )
                continue
            targets.extend(_build_file_target(item, options, out_dir) for item in files)
            continue
        targets.append(_build_file_target(path, options, out_dir))
    return (targets, pre_errors)


def _prepare_output_dir(out_dir_raw: str | None) -> Path | None:
    if out_dir_raw is None:
        return None
    out_dir = Path(out_dir_raw)
    if out_dir.exists() and not out_dir.is_dir():
        msg = f"{out_dir} is an existing file (not a directory), cannot create directory"
        raise OSError(msg)
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


class _SharedOptimizeKwargs(TypedDict):
    level: int
    interlace: oxipng.Interlacing
    filter: tuple[str, ...] | None
    fix_errors: bool
    force: bool
    optimize_alpha: bool | None
    bit_depth_reduction: bool | None
    color_type_reduction: bool | None
    palette_reduction: bool | None
    grayscale_reduction: bool | None
    idat_recoding: bool | None
    scale_16: bool | None
    fast_evaluation: bool | None
    timeout: float | None
    max_decompressed_size: int | None


def _shared_kwargs(options: CliOptions) -> _SharedOptimizeKwargs:
    return {
        "level": options.level,
        "interlace": options.interlace,
        "filter": options.filters,
        "fix_errors": options.fix,
        "force": options.force,
        "optimize_alpha": options.alpha or None,
        "bit_depth_reduction": False if options.no_bit_reduction else None,
        "color_type_reduction": False if options.no_color_reduction else None,
        "palette_reduction": False if options.no_palette_reduction else None,
        "grayscale_reduction": False if options.no_grayscale_reduction else None,
        "idat_recoding": False if options.no_recoding else None,
        "scale_16": options.scale_16 or None,
        "fast_evaluation": options.fast or None,
        "timeout": options.timeout,
        "max_decompressed_size": options.max_raw_size,
    }


def _write_stdout_bytes(data: bytes) -> None:
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def _execute_target(target: FileTarget, options: CliOptions) -> tuple[int, int]:
    strip = (
        oxipng.StripChunks.strip(options.strip_chunks)
        if options.strip_chunks is not None
        else oxipng.StripChunks.keep(options.keep_chunks)
        if options.keep_chunks is not None
        else options.strip_mode
    )
    deflate = (
        oxipng.Deflaters.zopfli(options.zopfli_iterations)
        if options.zopfli and options.zopfli_iterations is not None
        else oxipng.Deflater.zopfli
        if options.zopfli
        else oxipng.Deflaters.libdeflater(options.compression)
        if options.compression is not None
        else None
    )
    shared = _shared_kwargs(options)

    if target.input_path is None:
        raw = sys.stdin.buffer.read()
        optimized = oxipng.optimize_from_memory(raw, strip=strip, deflate=deflate, **shared)
        if target.to_stdout:
            _write_stdout_bytes(optimized)
        elif target.output_path is not None:
            target.output_path.write_bytes(optimized)
        return (len(raw), len(optimized))

    if target.to_stdout:
        raw = target.input_path.read_bytes()
        optimized = oxipng.optimize_from_memory(raw, strip=strip, deflate=deflate, **shared)
        _write_stdout_bytes(optimized)
        return (len(raw), len(optimized))

    if options.dry_run:
        result = oxipng.analyze(target.input_path, strip=strip, deflate=deflate, **shared)
        return (result.original_size, result.optimized_size)

    in_size = target.input_path.stat().st_size
    oxipng.optimize(
        target.input_path,
        target.output_path,
        strip=strip,
        deflate=deflate,
        backup=options.backup,
        preserve_attrs=options.preserve,
        **shared,
    )
    written = (
        target.output_path
        if target.output_path is not None and target.output_path.exists()
        else target.input_path
    )
    return (in_size, written.stat().st_size)


def _run_target(target: FileTarget, options: CliOptions) -> TargetOutcome:
    try:
        in_size, out_size = _execute_target(target, options)
    except (OSError, ValueError, oxipng.PngError) as exc:
        sys.stderr.write(f"{PROG_NAME}: {target.label}: {exc}\n")
        return TargetOutcome(target, None, None, str(exc))
    return TargetOutcome(target, in_size, out_size, None)


def _format_3sf(value: float) -> str:
    magnitude = abs(value)
    if magnitude < THREE_SF_LOW:
        return f"{value:.2f}"
    if magnitude < THREE_SF_HIGH:
        return f"{value:.1f}"
    return f"{value:.0f}"


def format_bytes(count: int, *, include_raw: bool) -> str:
    """Format a byte count using IEC units to three significant figures."""
    magnitude = abs(count)
    if magnitude < KIB:
        formatted = f"{count} bytes"
    elif magnitude < MIB:
        formatted = f"{_format_3sf(count / KIB)} KiB"
    elif magnitude < GIB:
        formatted = f"{_format_3sf(count / MIB)} MiB"
    else:
        formatted = f"{_format_3sf(count / GIB)} GiB"
    if include_raw and magnitude >= KIB:
        return f"{formatted} ({count} bytes)"
    return formatted


def _write_json_results(outcomes: list[TargetOutcome], options: CliOptions) -> None:
    entries: list[dict[str, object]] = []
    for outcome in outcomes:
        if outcome.error is not None:
            entries.append(
                {
                    "input": outcome.target.label,
                    "status": "error",
                    "error": outcome.error,
                }
            )
            continue
        output_value: str | None
        if options.dry_run:
            output_value = None
        elif outcome.target.output_path is not None:
            output_value = str(outcome.target.output_path)
        else:
            output_value = outcome.target.label
        entries.append(
            {
                "input": outcome.target.label,
                "status": "success",
                "output": output_value,
                "insize": outcome.in_size,
                "outsize": outcome.out_size,
            }
        )
    sys.stdout.write(json.dumps({"results": entries}, separators=(",", ":")))


def _write_verbose_details(succeeded: list[TargetOutcome]) -> None:
    sys.stdout.write(f"{PROG_NAME} {_package_version()}\n\n")
    for outcome in succeeded:
        sys.stdout.write(f"{outcome.target.label}: {outcome.in_size} -> {outcome.out_size} bytes\n")
    sys.stdout.write("--------------------\n")


def _write_not_optimized_note(count: int) -> None:
    if count == 1:
        sys.stdout.write("(1 file could not be optimized further)\n")
    elif count > 1:
        sys.stdout.write(f"({count} files could not be optimized further)\n")


def _write_summary(outcomes: list[TargetOutcome], options: CliOptions) -> None:
    succeeded = [o for o in outcomes if o.error is None]
    total_in = sum(o.in_size or 0 for o in succeeded)
    total_out = sum(o.out_size or 0 for o in succeeded)
    not_optimized = sum(1 for o in succeeded if not options.force and o.in_size == o.out_size)
    saved = total_in - total_out
    percent = (saved / total_in * 100.0) if total_in > 0 else 0.0

    if options.verbose > 0:
        _write_verbose_details(succeeded)

    sys.stdout.write(f"Files processed: {len(succeeded)}/{len(outcomes)}\n")
    sys.stdout.write(f"Input size: {format_bytes(total_in, include_raw=True)}\n")
    sys.stdout.write(f"Output size: {format_bytes(total_out, include_raw=True)}\n")
    sys.stdout.write(f"Total saved: {format_bytes(saved, include_raw=False)} ({percent:.2f}%)\n")
    _write_not_optimized_note(not_optimized)
    if options.dry_run:
        sys.stdout.write("Dry run, no changes saved\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Optimize each target and return a process exit code."""
    options = parse_options(argv)
    try:
        out_dir = _prepare_output_dir(options.out_dir)
    except OSError as exc:
        sys.stderr.write(f"{PROG_NAME}: {exc}\n")
        return EXIT_ERROR

    targets, pre_errors = _collect_targets(options, out_dir)
    if (options.out is not None or options.stdout) and len(targets) > 1:
        flag = "--out" if options.out is not None else "--stdout"
        sys.stderr.write(f"{PROG_NAME}: error: {flag} needs exactly one input file\n")
        return 2

    outcomes = pre_errors + [_run_target(target, options) for target in targets]
    using_stdout = any(target.to_stdout for target in targets)

    if not using_stdout:
        if options.json_output:
            _write_json_results(outcomes, options)
        elif not options.quiet:
            _write_summary(outcomes, options)

    if any(outcome.error is not None for outcome in outcomes):
        return EXIT_ERROR
    if not outcomes:
        return EXIT_NO_FILES
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
