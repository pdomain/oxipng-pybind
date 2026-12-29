"""Run external commands for the repository scripts."""

from __future__ import annotations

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
