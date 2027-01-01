"""Command-line entry point for optimizing PNG files.

Flags track upstream Rust `oxipng` 10.2.1 as far as `oxipng-pybind` bindings
support.
"""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

from oxipng._cli.arguments import PROG_NAME, CliOptions, package_version, parse_options
from oxipng._cli.execution import run_targets
from oxipng._cli.targets import TargetOutcome, collect_targets, prepare_output_dir
from oxipng._cli.values import GIB, KIB, MIB

if TYPE_CHECKING:
    from collections.abc import Sequence

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_FILES = 3

__all__ = ["CliOptions", "format_bytes", "main", "parse_options"]

THREE_SF_LOW = 9.995
THREE_SF_HIGH = 99.95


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
    sys.stdout.write(f"{PROG_NAME} {package_version()}\n\n")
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
        out_dir = prepare_output_dir(options.out_dir)
    except OSError as exc:
        sys.stderr.write(f"{PROG_NAME}: {exc}\n")
        return EXIT_ERROR

    targets, pre_errors = collect_targets(options, out_dir)
    if (options.out is not None or options.stdout) and len(targets) > 1:
        flag = "--out" if options.out is not None else "--stdout"
        sys.stderr.write(f"{PROG_NAME}: error: {flag} needs exactly one input file\n")
        return 2

    outcomes = pre_errors + run_targets(targets, options)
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
