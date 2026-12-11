"""Argument parser construction, cross-option validation, and `CliOptions`."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from importlib import metadata
from typing import TYPE_CHECKING

import oxipng
from oxipng._cli.chunks import parse_keep, parse_strip
from oxipng._cli.values import (
    INTERLACE_VALUES,
    parse_byte_size,
    parse_filters,
    parse_level,
    parse_timeout,
    parse_zc_level,
    parse_zi_iterations,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

PROG_NAME = "oxipng-py"
DISTRIBUTION_NAME = "oxipng-pybind"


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


def package_version() -> str:
    """Return the installed distribution version or `'unknown'`."""
    try:
        return metadata.version(DISTRIBUTION_NAME)
    except metadata.PackageNotFoundError:
        return "unknown"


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
        type=parse_strip,
        metavar="MODE",
        help="strip metadata: none, safe, all, or comma-separated chunk names",
    )
    strip_group.add_argument(
        "--keep",
        type=parse_keep,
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
        type=parse_filters,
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
        type=parse_zc_level,
        metavar="LEVEL",
        help="libdeflater compression level (0-12)",
    )
    parser.add_argument(
        "--zi",
        dest="zopfli_iterations",
        type=parse_zi_iterations,
        metavar="ITERATIONS",
        help="Zopfli iterations (1-255; requires -z/--zopfli)",
    )
    parser.add_argument("--fix", action="store_true", help="try to fix PNG decode errors")
    parser.add_argument("--force", action="store_true", help="write output even if larger")
    parser.add_argument(
        "--timeout", type=parse_timeout, metavar="SECONDS", help="per-file time limit"
    )
    parser.add_argument(
        "--max-raw-size",
        dest="max_raw_size",
        type=parse_byte_size,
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
        version=f"%(prog)s {package_version()}",
    )
    parser.add_argument(
        "files", nargs="+", metavar="FILE", help="PNG files to optimize (use '-' for stdin)"
    )
    parser.add_argument(
        "-o", "--opt", type=parse_level, default=2, metavar="LEVEL", help="0-6 or max (default: 2)"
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
