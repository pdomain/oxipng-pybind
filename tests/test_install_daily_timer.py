"""Tests for the copy-based systemd daily timer installer."""

from __future__ import annotations

import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "scripts" / "install_daily_timer.sh"
SYSTEMD_DIR = ROOT / "systemd"
UNITS = ("oxipng-pybind-daily.service", "oxipng-pybind-daily.timer")


def _run_installer(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed local installer invocation without shell.
        [str(INSTALLER), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_scratch_prefix_install_copies_units_without_symlinks(tmp_path: Path) -> None:
    """Install into a scratch prefix and verify copies, modes, and no symlinks."""
    prefix = tmp_path / "prefix"
    result = _run_installer("--prefix", str(prefix))
    assert result.returncode == 0, result.stderr

    unit_dir = prefix / "systemd" / "user"
    assert stat.S_IMODE(unit_dir.stat().st_mode) == 0o755

    for unit in UNITS:
        src = SYSTEMD_DIR / unit
        dst = unit_dir / unit
        assert dst.exists(), f"missing installed unit {dst}"
        assert not dst.is_symlink(), f"installed unit must not be a symlink: {dst}"
        assert dst.is_file()
        assert stat.S_IMODE(dst.stat().st_mode) == 0o644
        assert dst.read_text(encoding="utf-8") == src.read_text(encoding="utf-8")


def test_installer_replaces_existing_symlink_with_regular_copy(tmp_path: Path) -> None:
    """An existing symlink at the destination is replaced with a regular copied file."""
    prefix = tmp_path / "prefix"
    unit_dir = prefix / "systemd" / "user"
    unit_dir.mkdir(parents=True)
    stale_link = unit_dir / "oxipng-pybind-daily.service"
    stale_link.symlink_to(SYSTEMD_DIR / "oxipng-pybind-daily.service")
    assert stale_link.is_symlink()

    result = _run_installer("--prefix", str(prefix))
    assert result.returncode == 0, result.stderr
    assert not stale_link.is_symlink()
    assert stale_link.is_file()
    assert stat.S_IMODE(stale_link.stat().st_mode) == 0o644


def test_installer_rejects_enable_with_prefix(tmp_path: Path) -> None:
    """Scratch-prefix installs must reject --enable."""
    result = _run_installer("--prefix", str(tmp_path / "prefix"), "--enable")
    assert result.returncode == 2
    assert "--enable cannot be combined with --prefix" in result.stderr


def test_systemd_analyze_verify_on_scratch_install(tmp_path: Path) -> None:
    """Verify installed units with systemd-analyze when available."""
    systemd_analyze = shutil.which("systemd-analyze")
    if systemd_analyze is None:
        pytest.skip("systemd-analyze not available on PATH")

    prefix = tmp_path / "prefix"
    install_result = _run_installer("--prefix", str(prefix))
    assert install_result.returncode == 0, install_result.stderr

    unit_dir = prefix / "systemd" / "user"
    verify_result = subprocess.run(  # noqa: S603 - fixed systemd-analyze invocation on scratch units.
        [
            systemd_analyze,
            "verify",
            "--user",
            str(unit_dir / "oxipng-pybind-daily.service"),
            str(unit_dir / "oxipng-pybind-daily.timer"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert verify_result.returncode == 0, verify_result.stderr + verify_result.stdout
