"""Run commands and write workflow outputs for the repository scripts."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


def resolve_executable(name: str) -> str:
    """Resolve an executable path for subprocess calls."""
    if Path(name).is_absolute():
        return name
    executable = shutil.which(name)
    if executable is None:
        raise RuntimeError(f"{name} executable not found on PATH")
    return executable


def run_captured(
    command: Sequence[str], *, cwd: Path, check: bool = False
) -> subprocess.CompletedProcess[str]:
    """Run a command without a shell and capture its text output."""
    return subprocess.run(
        [resolve_executable(command[0]), *command[1:]],
        cwd=cwd,
        check=check,
        capture_output=True,
        text=True,
    )


def run_streamed(command: Sequence[str], *, cwd: Path) -> None:
    """Run a command without a shell, streaming its output; raise if it fails."""
    subprocess.run([resolve_executable(command[0]), *command[1:]], cwd=cwd, check=True)


def emit_github_output(name: str, value: str) -> None:
    """Write a GitHub Actions output when running in Actions."""
    if "\n" in name or "\r" in name or "\n" in value or "\r" in value:
        raise ValueError("GitHub output names and values must not contain newlines")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as handle:
            handle.write(f"{name}={value}\n")
