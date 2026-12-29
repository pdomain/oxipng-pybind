"""Tests for justfile developer workflow guarantees."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.helpers.workflows import RUST_TOOLCHAIN_VERSION

API_TEST_TARGETS = (
    "tests/test_api_surface.py",
    "tests/test_cli.py",
    "tests/test_optimize_file_api.py",
    "tests/test_optimize_memory_api.py",
    "tests/test_option_validation.py",
    "tests/test_pyoxipng_compat.py",
    "tests/test_raw_image_api.py",
)
API_TEST_COMMAND = f"uv run --no-sync --group dev pytest {' '.join(API_TEST_TARGETS)} -v -ra"


def _recipe_body(justfile: str, recipe: str) -> str:
    match = re.search(rf"(?m)^{re.escape(recipe)}(?:\s[^:\n]*)?:", justfile)
    assert match is not None, f"recipe {recipe} not found in justfile"
    start = match.start()
    next_blank = justfile.find("\n\n", start)
    return justfile[start:] if next_blank == -1 else justfile[start:next_blank]


def test_python_test_recipes_preserve_editable_extension_after_build() -> None:
    justfile = Path("justfile").read_text(encoding="utf-8")

    for recipe in ("test-py", "coverage"):
        body = _recipe_body(justfile, recipe)

        assert "uv run --group dev maturin develop --quiet" in body
        assert "uv run --no-sync --group dev pytest" in body


def test_bootstrap_preserves_rustup_shell_installer_for_developer_convenience() -> None:
    justfile = Path("justfile").read_text(encoding="utf-8")

    assert "https://sh.rustup.rs | sh" in justfile
    assert "rustup-init" not in justfile
    assert "sha256sum -c" not in justfile


def test_bootstrap_installs_cargo_deny_through_cargo_install() -> None:
    justfile = Path("justfile").read_text(encoding="utf-8")

    assert "cargo install --locked cargo-deny" in justfile
    assert "tar -xzf" not in justfile
    assert 'find "$$tmp_dir"' not in justfile


def test_bootstrap_enforces_pinned_cargo_deny_version() -> None:
    justfile = Path("justfile").read_text(encoding="utf-8")
    bootstrap_body = _recipe_body(justfile, "bootstrap-rust")
    rust_deny_body = _recipe_body(justfile, "rust-deny")

    assert 'CARGO_DENY_VERSION := "' in justfile
    assert (
        'cargo-deny --version | grep -Fqx "cargo-deny {{ CARGO_DENY_VERSION }}"' in bootstrap_body
    )
    assert (
        'cargo install --locked cargo-deny --version "{{ CARGO_DENY_VERSION }}"' in bootstrap_body
    )
    assert "cargo-deny --version" not in rust_deny_body


def test_bootstrap_rust_version_matches_ci_toolchain() -> None:
    """Local bootstrap installs the same reviewed Rust toolchain CI uses.

    The pin must stay current with `RUST_TOOLCHAIN_VERSION`; drifting to an
    older toolchain breaks `just ci` when a pinned tool (for example
    cargo-deny) raises its minimum supported Rust version.
    """
    justfile = Path("justfile").read_text(encoding="utf-8")
    match = re.search(r'(?m)^RUST_VERSION := "([^"]+)"$', justfile)

    assert match is not None, "justfile must define RUST_VERSION"
    assert match.group(1) == RUST_TOOLCHAIN_VERSION


def test_dependency_audit_includes_lockfile_python_audit() -> None:
    justfile = Path("justfile").read_text(encoding="utf-8")

    assert "py-audit-lock:" in justfile
    assert "dependency-audit: rust-deny py-audit-lock" in justfile
    assert "uv audit --locked" in justfile
    assert "pip-audit" not in justfile
    assert "uv export --locked" not in justfile


@pytest.mark.skipif(shutil.which("just") is None, reason="requires just")
def test_pre_commit_tooling_keeps_selected_project_environment(tmp_path: Path) -> None:
    just_bin = shutil.which("just")
    assert just_bin is not None
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / ".nobackup").touch()
    uv = bin_dir / "uv"
    uv.write_text(
        "#!/bin/sh\n"
        + 'printf "%s|%s\\n" "$UV_PROJECT_ENVIRONMENT" "$*" >> "$UV_RECORD"\n'
        + 'if [ "$1" = "sync" ]; then mkdir -p "$UV_PROJECT_ENVIRONMENT"; fi\n',
        encoding="utf-8",
    )
    uv.chmod(0o755)
    project_env = tmp_path / "project-python310"
    record = tmp_path / "uv-record"

    subprocess.run(  # noqa: S603 - fixed just invocation against repo justfile in temporary working dir.
        [
            just_bin,
            "--justfile",
            str(Path("justfile").resolve()),
            "--working-directory",
            str(tmp_path),
            "md-lint",
            "pre-commit-check",
        ],
        cwd=tmp_path,
        env=os.environ
        | {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "UV_PROJECT_ENVIRONMENT": str(project_env),
            "UV_RECORD": str(record),
        },
        check=True,
        capture_output=True,
        text=True,
    )

    calls = record.read_text(encoding="utf-8").splitlines()
    assert len(calls) == 3
    assert calls[0].startswith(f"{tmp_path / '.cache/pre-commit'}|sync --locked ")
    assert "--only-group lint" in calls[0]
    for call in calls[1:]:
        assert call.startswith(f"{project_env}|run --no-project --python ")
        assert str(tmp_path / ".cache/pre-commit/bin/pre-commit") in call
    assert calls[1].endswith("run markdownlint-cli2 --all-files")
    assert calls[2].endswith("run --all-files")


def test_wheel_build_uses_locked_cargo_dependencies() -> None:
    """Wheel build commands use locked Cargo dependencies."""
    justfile = Path("justfile").read_text(encoding="utf-8")

    assert "maturin build --release --locked" in justfile


def test_release_artifact_recipes_use_uv_and_verify_both_formats() -> None:
    """Local release builds use uv and verify the wheel and sdist."""
    justfile = Path("justfile").read_text(encoding="utf-8")

    assert "build: release-artifacts" in justfile
    release_body = _recipe_body(justfile, "release-artifacts")
    wheel_body = _recipe_body(justfile, "wheel")
    sdist_body = _recipe_body(justfile, "sdist")
    verify_body = _recipe_body(justfile, "verify-release-artifacts")

    assert '"{{ just_executable() }}" wheel' in release_body
    assert '"{{ just_executable() }}" sdist' in release_body
    assert '"{{ just_executable() }}" verify-release-artifacts' in release_body
    assert "uv run --locked --group dev maturin build" in wheel_body
    assert "uv run --locked --group dev maturin sdist" in sdist_body
    assert "uv run --locked --group dev python scripts/verify_release_artifacts.py" in verify_body
    assert " pip " not in release_body + wheel_body + sdist_body + verify_body


def test_refresh_actions_recipe_syncs_reviewed_allowlist() -> None:
    """`just refresh-actions` bumps pins and syncs the reviewed allowlist locally."""
    justfile = Path("justfile").read_text(encoding="utf-8")
    body = _recipe_body(justfile, "refresh-actions")

    assert "-m scripts.update_github_actions --sync-reviewed-refs" in body
    assert "tests/repo_policy/test_workflow_security.py" in body
    assert "tests/repo_policy/test_justfile.py" in body


def test_accept_refresh_pr_recipe_prepares_pr_but_stops_before_merge() -> None:
    """`just accept-refresh-pr` gets the PR green but leaves the merge to a human."""
    justfile = Path("justfile").read_text(encoding="utf-8")
    body = _recipe_body(justfile, "accept-refresh-pr")

    assert "git rebase origin/master" in body
    assert "-m scripts.update_github_actions --sync-reviewed-refs" in body
    # The recipe surfaces the merge command but never runs the merge itself.
    assert 'echo "  gh pr merge' in body
    assert "--auto" not in body


def test_justfile_has_local_api_matrix_recipe() -> None:
    """Local API matrix mirrors the supported Python and ABI feature lanes."""
    justfile = Path("justfile").read_text(encoding="utf-8")
    body = _recipe_body(justfile, "api-matrix")

    for version in ("3.10", "3.11", "3.12", "3.13", "3.14"):
        assert version in body
    assert "abi3-py310" in body
    assert "abi3-py311" in body
    assert "UV_PROJECT_ENVIRONMENT=.cache/venv-api-{}" in body
    assert "UV_PROJECT_ENV=" not in body
    assert "command -v wait-for-cpu" in body
    assert 'set -- wait-for-cpu -- "$@"' in body
    assert 'xargs -P 5 -I {} "$@"' in body
    assert "uv sync --locked --group dev" in body
    assert API_TEST_COMMAND in body


def test_check_and_ci_run_cli_parity() -> None:
    justfile = Path("justfile").read_text(encoding="utf-8")

    parity_body = _recipe_body(justfile, "check-cli-parity")
    assert parity_body.splitlines()[1].strip() == (
        "uv run --no-sync --group dev python -m scripts.scan_upstream_surface --check-cli"
    )
    assert "check-cli-parity" in _recipe_body(justfile, "check").splitlines()[0].split()
    assert "check" in _recipe_body(justfile, "ci").splitlines()[0].split()


def test_justfile_wires_scratch_routing_and_standard_gates() -> None:
    """Justfile wires .env.just scratch routing, pytest reminder, docs, and sprawl."""
    justfile = Path("justfile").read_text(encoding="utf-8")

    assert 'set dotenv-filename := ".env.just"' in justfile
    assert "set positional-arguments" in justfile
    assert "# agent-practice-builds: pytest" in justfile
    assert "scripts/with-build-scratch" in _recipe_body(justfile, "test")
    for recipe in ("rust-lint", "rust-lint-fix"):
        assert "scripts/with-build-scratch cargo clippy" in _recipe_body(justfile, recipe)
    assert "scripts/clean-build-scratch oxipng-pybind" in _recipe_body(justfile, "clean")
    assert "copy-build-scratch-env" in _recipe_body(justfile, "install-worktree-hook")
    assert "sprawl *args:" in justfile
    assert "sprawl-audit *args:" in justfile
    check_body = _recipe_body(justfile, "check")
    for required in ("format-check", "pre-commit-check", "lint", "test", "build", "smoke", "docs"):
        assert required in check_body
    check_dependencies = check_body.splitlines()[0].split()
    assert check_dependencies.index("build") < check_dependencies.index("smoke")
    assert "sprawl" in check_body
    assert "_wait-cpu:" in justfile
    for gated in ("test", "typecheck", "check", "ci"):
        assert "_wait-cpu" in _recipe_body(justfile, gated).splitlines()[0].split()
    assert "ci: _wait-cpu setup-env check" in justfile


def test_justfile_has_daily_check_recipe() -> None:
    """`just daily-check` runs the scripts.daily_check module with CPU gating."""
    justfile = Path("justfile").read_text(encoding="utf-8")
    body = _recipe_body(justfile, "daily-check")

    assert "_wait-cpu" in body.splitlines()[0].split()
    assert 'uv run --no-sync --group dev python -m scripts.daily_check "$@"' in body
