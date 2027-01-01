"""Deterministic optimize-call count budget for oxipng.cli multi-PNG batches."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path
from typing import Any
from unittest.mock import patch

import oxipng
from oxipng.cli import main as cli_main
from tests.helpers.png import assert_png_path, make_stdlib_png_bytes, png_chunk_names

_BATCH_NAMES: tuple[str, ...] = ("a.png", "b.png", "c.png", "d.png")


def measure_cli_batch_optimize() -> dict[str, int]:
    """Run oxipng.cli on a synthetic multi-PNG batch and count oxipng.optimize calls."""
    calls: Counter[str] = Counter()
    lock = threading.Lock()
    real_optimize = oxipng.optimize

    def counting_optimize(input_path: str | Path, *args: Any, **kwargs: Any) -> None:
        with lock:
            calls[Path(input_path).name] += 1
        real_optimize(input_path, *args, **kwargs)

    sample = make_stdlib_png_bytes()
    with tempfile.TemporaryDirectory(prefix="oxipng-cli-perf-") as scratch:
        folder = Path(scratch)
        targets = [folder / name for name in _BATCH_NAMES]
        for path in targets:
            path.write_bytes(sample)

        with patch.object(oxipng, "optimize", side_effect=counting_optimize):
            exit_code = cli_main(
                ["-o", "1", "--strip", "all", "--quiet", *(str(p) for p in targets)]
            )

        if exit_code != 0:
            raise AssertionError(f"oxipng.cli exited with {exit_code}")
        for path in targets:
            assert_png_path(path)
            if b"tEXt" in png_chunk_names(path.read_bytes()):
                raise AssertionError(f"tEXt chunk was not stripped from {path.name}")

    counts = {f"optimize.{name}": count for name, count in sorted(calls.items())}
    counts["optimize.total"] = sum(calls.values())
    return counts


_NATIVE_OPTIONS: dict[str, Any] = {
    "level": 0,
    "strip": "all",
    "idat_recoding": False,
    "bit_depth_reduction": False,
    "color_type_reduction": False,
    "palette_reduction": False,
    "grayscale_reduction": False,
    "optimize_alpha": False,
}


def measure_native_optimize(iterations: int = 80) -> int:
    """Run deterministic single-threaded native oxipng.optimize for instruction budgeting."""
    sample = make_stdlib_png_bytes()
    total_bytes = 0
    with tempfile.TemporaryDirectory(prefix="oxipng-native-perf-") as scratch:
        src, dst = Path(scratch) / "sample.png", Path(scratch) / "optimized.png"
        src.write_bytes(sample)
        for _ in range(iterations):
            oxipng.optimize(src, dst, **_NATIVE_OPTIONS)
            total_bytes += dst.stat().st_size
        assert_png_path(dst)
    return total_bytes


if __name__ == "__main__":
    if sys.argv[1:] == ["--native"]:
        measure_native_optimize()
    else:
        sys.stdout.write(f"{json.dumps(measure_cli_batch_optimize())}\n")
