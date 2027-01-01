"""Target optimization execution using the `oxipng` Python API."""

from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import TYPE_CHECKING, TypedDict

import oxipng
from oxipng._cli.arguments import PROG_NAME
from oxipng._cli.targets import TargetOutcome

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from oxipng._cli.arguments import CliOptions
    from oxipng._cli.targets import FileTarget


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


def _deliver_memory_output(
    target: FileTarget,
    raw_size: int,
    optimized: bytes,
) -> tuple[int, int]:
    if target.to_stdout:
        _write_stdout_bytes(optimized)
    elif target.output_path is not None:
        target.output_path.write_bytes(optimized)
    return (raw_size, len(optimized))


def _written_output_size(input_path: Path, output_path: Path | None) -> int:
    written = output_path if output_path is not None and output_path.exists() else input_path
    return written.stat().st_size


def _execute_target(target: FileTarget, options: CliOptions) -> tuple[int, int]:
    strip = options.strip_mode
    if options.strip_chunks is not None:
        strip = oxipng.StripChunks.strip(options.strip_chunks)
    elif options.keep_chunks is not None:
        strip = oxipng.StripChunks.keep(options.keep_chunks)

    deflate = None
    if options.zopfli and options.zopfli_iterations is not None:
        deflate = oxipng.Deflaters.zopfli(options.zopfli_iterations)
    elif options.zopfli:
        deflate = oxipng.Deflater.zopfli
    elif options.compression is not None:
        deflate = oxipng.Deflaters.libdeflater(options.compression)

    shared = _shared_kwargs(options)

    if target.input_path is None:
        raw = sys.stdin.buffer.read()
        optimized = oxipng.optimize_from_memory(raw, strip=strip, deflate=deflate, **shared)
        return _deliver_memory_output(target, len(raw), optimized)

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
    return (in_size, _written_output_size(target.input_path, target.output_path))


def run_target(target: FileTarget, options: CliOptions) -> TargetOutcome:
    """Optimize one target and capture expected I/O or PNG errors as an outcome."""
    try:
        in_size, out_size = _execute_target(target, options)
    except (OSError, ValueError, oxipng.PngError) as exc:
        sys.stderr.write(f"{PROG_NAME}: {target.label}: {exc}\n")
        return TargetOutcome(target, None, None, str(exc))
    return TargetOutcome(target, in_size, out_size, None)


def _has_colliding_outputs(targets: Sequence[FileTarget]) -> bool:
    seen: set[Path] = set()
    for target in targets:
        destination = target.output_path or target.input_path
        if destination is None:
            continue
        resolved = destination.resolve()
        if resolved in seen:
            return True
        seen.add(resolved)
    return False


def run_targets(targets: Sequence[FileTarget], options: CliOptions) -> list[TargetOutcome]:
    """Optimize targets in parallel when safe, preserving input order."""
    worker_count = min(len(targets), max(1, os.cpu_count() or 1))
    use_sequential = (
        options.sequential
        or worker_count <= 1
        or options.stdout
        or any(target.to_stdout or target.input_path is None for target in targets)
        or (not options.dry_run and _has_colliding_outputs(targets))
    )
    if use_sequential:
        return [run_target(target, options) for target in targets]
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        return list(executor.map(partial(run_target, options=options), targets))
