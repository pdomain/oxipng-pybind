"""Input discovery, output directory preparation, and target models."""

from __future__ import annotations

import glob
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from oxipng._cli.arguments import PROG_NAME

if TYPE_CHECKING:
    from oxipng._cli.arguments import CliOptions

PNG_EXTENSIONS: frozenset[str] = frozenset({".png", ".apng"})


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


def prepare_output_dir(out_dir_raw: str | None) -> Path | None:
    """Create and return the `--dir` output directory, or `None` if unset."""
    if out_dir_raw is None:
        return None
    out_dir = Path(out_dir_raw)
    if out_dir.exists() and not out_dir.is_dir():
        msg = f"{out_dir} is an existing file (not a directory), cannot create directory"
        raise OSError(msg)
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def collect_targets(
    options: CliOptions,
    out_dir: Path | None,
) -> tuple[list[FileTarget], list[TargetOutcome]]:
    """Resolve input arguments into optimization targets and discovery errors."""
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
