"""Tests for dependency refresh release classification."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import classify_dependency_refresh
from scripts.classify_dependency_refresh import CargoPackageKey, Classification, classify_refresh
from tests.helpers.automation import RunRecorder, fake_which


def test_uv_lock_only_change_is_no_release_needed() -> None:
    """Python tooling lockfile churn does not require a package release."""
    classification = classify_refresh(
        {"uv.lock"},
        python_runtime_changed=False,
        cargo_runtime_packages=set(),
    )

    assert classification.release_needed is False
    assert classification.label == "no-release-needed"
    assert "tooling" in classification.reason


def test_runtime_cargo_lock_change_is_release_needed() -> None:
    """Cargo runtime graph changes affect built wheels."""
    package = CargoPackageKey(
        name="libdeflater",
        version="1.24.0",
        source="registry+https://github.com/rust-lang/crates.io-index",
    )

    classification = classify_refresh(
        {"Cargo.lock"},
        python_runtime_changed=False,
        cargo_runtime_packages={package},
    )

    assert classification.release_needed is True
    assert classification.label == "release-needed"
    assert "libdeflater@1.24.0" in classification.reason


def test_python_project_dependencies_change_is_release_needed() -> None:
    """Python runtime dependency metadata changes affect published installs."""
    classification = classify_refresh(
        {"pyproject.toml", "uv.lock"},
        python_runtime_changed=True,
        cargo_runtime_packages=set(),
    )

    assert classification.release_needed is True
    assert classification.label == "release-needed"
    assert "[project.dependencies]" in classification.reason


def test_cargo_toml_change_is_release_needed() -> None:
    """Cargo manifest changes are conservative release-affecting changes."""
    classification = classify_refresh(
        {"Cargo.toml"},
        python_runtime_changed=False,
        cargo_runtime_packages=set(),
    )

    assert classification.release_needed is True
    assert classification.label == "release-needed"


def test_duplicate_cargo_package_names_are_preserved_and_changed_independently() -> None:
    """Cargo.lock packages are keyed by name, version, and source."""
    old_lock = """
[[package]]
name = "windows-sys"
version = "0.52.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
checksum = "old-52"

[[package]]
name = "windows-sys"
version = "0.59.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
checksum = "old-59"
""".lstrip()
    new_lock = old_lock.replace('checksum = "old-52"', 'checksum = "new-52"').replace(
        'checksum = "old-59"', 'checksum = "new-59"'
    )

    packages = classify_dependency_refresh.cargo_lock_packages(new_lock)
    changed = classify_dependency_refresh.changed_cargo_lock_packages(old_lock, new_lock)

    first = CargoPackageKey(
        name="windows-sys",
        version="0.52.0",
        source="registry+https://github.com/rust-lang/crates.io-index",
    )
    second = CargoPackageKey(
        name="windows-sys",
        version="0.59.0",
        source="registry+https://github.com/rust-lang/crates.io-index",
    )
    assert set(packages) == {first, second}
    assert changed == {first, second}


def test_duplicate_cargo_package_versions_classify_independently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Runtime classification keeps duplicate package names separate."""
    first = CargoPackageKey(
        name="windows-sys",
        version="0.52.0",
        source="registry+https://github.com/rust-lang/crates.io-index",
    )
    second = CargoPackageKey(
        name="windows-sys",
        version="0.59.0",
        source="registry+https://github.com/rust-lang/crates.io-index",
    )

    def reaches_shipped_graph(package: CargoPackageKey) -> bool:
        return package == second

    monkeypatch.setattr(
        classify_dependency_refresh,
        "cargo_package_reaches_shipped_graph",
        reaches_shipped_graph,
    )

    classification = classify_dependency_refresh.classify_refresh_from_changes(
        {"Cargo.lock"},
        python_runtime_changed=False,
        changed_cargo_packages={first, second},
    )

    assert classification.release_needed is True
    assert "windows-sys@0.59.0" in classification.reason
    assert "windows-sys@0.52.0" not in classification.reason


def test_inverse_cargo_tree_uses_precise_package_spec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Inverse cargo tree calls include source, name, and version."""
    package = CargoPackageKey(
        name="windows-sys",
        version="0.59.0",
        source="registry+https://github.com/rust-lang/crates.io-index",
    )
    recorder = RunRecorder(stdout="oxipng-pybind v10.1.1\n")

    monkeypatch.setattr(shutil, "which", fake_which())
    monkeypatch.setattr(subprocess, "run", recorder)

    assert classify_dependency_refresh.cargo_package_reaches_shipped_graph(package) is True
    assert len(recorder.calls) == 1
    call = recorder.calls[0]
    assert call.command == [
        "/fake/bin/cargo",
        "tree",
        "--locked",
        "--edges",
        "normal,build",
        "-i",
        "registry+https://github.com/rust-lang/crates.io-index#windows-sys@0.59.0",
    ]
    assert call.cwd == classify_dependency_refresh.ROOT
    assert call.check is False
    assert call.capture_output is True
    assert call.text is True


@pytest.mark.parametrize(
    "files",
    [
        {".pre-commit-config.yaml"},
        {".pre-commit-config.yaml", "README.md", "docs/process/dependency-health.md"},
    ],
)
def test_pre_commit_and_formatting_only_refreshes_are_no_release_needed(
    files: set[str],
) -> None:
    """Hook and formatting-only refreshes do not affect published artifacts."""
    classification = classify_refresh(
        files,
        python_runtime_changed=False,
        cargo_runtime_packages=set(),
    )

    assert classification.release_needed is False
    assert classification.label == "no-release-needed"
    assert "No published runtime dependency changes" in classification.reason


def test_run_stdout_uses_resolved_executable_and_preserves_stdout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Command helpers resolve executable paths before invoking subprocesses."""
    recorder = RunRecorder(stdout="clean\n")

    monkeypatch.setattr(shutil, "which", fake_which())
    monkeypatch.setattr(subprocess, "run", recorder)

    assert classify_dependency_refresh.run_stdout(["git", "status"]) == "clean\n"
    assert len(recorder.calls) == 1
    call = recorder.calls[0]
    assert call.command == ["/fake/bin/git", "status"]
    assert call.cwd == classify_dependency_refresh.ROOT
    assert call.check is True
    assert call.capture_output is True
    assert call.text is True


def test_run_stdout_raises_when_executable_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing subprocess executables fail with a clear classifier error."""

    def fake_which(_name: str) -> None:
        return None

    monkeypatch.setattr(shutil, "which", fake_which)

    with pytest.raises(RuntimeError, match="unable to find executable"):
        classify_dependency_refresh.run_stdout(["git", "status"])


@pytest.mark.parametrize("bad_name", ["bad\nname", "bad\rname"])
def test_emit_github_output_rejects_newline_names(
    tmp_path: Path,
    bad_name: str,
) -> None:
    """GitHub output names must not be able to inject additional output lines."""
    output_path = tmp_path / "github-output.txt"

    with pytest.raises(ValueError, match="must not contain newlines"):
        classify_dependency_refresh.emit_github_output(output_path, bad_name, "value")

    assert not output_path.exists()


@pytest.mark.parametrize("bad_value", ["bad\nvalue", "bad\rvalue"])
def test_emit_github_output_rejects_newline_values(
    tmp_path: Path,
    bad_value: str,
) -> None:
    """GitHub output values must not be able to inject additional output lines."""
    output_path = tmp_path / "github-output.txt"

    with pytest.raises(ValueError, match="must not contain newlines"):
        classify_dependency_refresh.emit_github_output(output_path, "name", bad_value)

    assert not output_path.exists()


def test_main_json_and_text_modes_preserve_github_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CLI --json and helpers emit structured verdicts while preserving text and GITHUB_OUTPUT."""
    verdict = Classification(False, "no-release-needed", "Only tooling changed.")
    expected = {"release_needed": False, "label": "no-release-needed", "reason": verdict.reason}
    assert verdict.to_dict() == expected
    assert json.loads(verdict.to_json()) == expected

    def fake_classify(_base_ref: str) -> Classification:
        return verdict

    monkeypatch.setattr(classify_dependency_refresh, "classify_workspace", fake_classify)
    github_output = tmp_path / "github-output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
    expected_lines = ["release-needed=false", "label=no-release-needed", f"reason={verdict.reason}"]
    assert classify_dependency_refresh.main(["--base-ref", "HEAD", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == expected
    assert github_output.read_text(encoding="utf-8").splitlines() == expected_lines
    github_output.unlink()
    assert classify_dependency_refresh.main(["--base-ref", "HEAD"]) == 0
    assert capsys.readouterr().out.strip() == verdict.reason
    assert github_output.read_text(encoding="utf-8").splitlines() == expected_lines
