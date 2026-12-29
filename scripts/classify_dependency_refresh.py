#!/usr/bin/env python3
"""Classify dependency refreshes by published-artifact impact."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import tomlkit

from scripts.cargo_lock_changes import (
    CargoPackageKey,
    cargo_package_reaches_shipped_graph,
    changed_cargo_lock_packages,
)
from scripts.commands import emit_github_output, run_captured

if TYPE_CHECKING:
    from collections.abc import Iterable

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Classification:
    """Dependency refresh release classification."""

    release_needed: bool
    label: str
    reason: str

    def to_dict(self) -> dict[str, bool | str]:
        """Return a JSON-serializable verdict dictionary."""
        return {
            "release_needed": self.release_needed,
            "label": self.label,
            "reason": self.reason,
        }

    def to_json(self) -> str:
        """Return the verdict formatted as a JSON object string."""
        return json.dumps(self.to_dict())


CargoRuntimePackage = CargoPackageKey | str


def run_stdout(command: list[str], *, cwd: Path = ROOT, check: bool = True) -> str:
    """Run a command and return stdout."""
    return run_captured(command, cwd=cwd, check=check).stdout


def changed_files(base_ref: str) -> set[str]:
    """Return file paths changed relative to the base ref."""
    output = run_stdout(["git", "diff", "--name-only", base_ref, "--"])
    return {line for line in output.splitlines() if line}


def git_file_at_ref(path: str, ref: str) -> str:
    """Return file contents at a git ref."""
    return run_stdout(["git", "show", f"{ref}:{path}"])


def pyproject_runtime_dependencies(pyproject_text: str) -> list[str]:
    """Return normalized project runtime dependency strings."""
    document = cast("dict[str, Any]", tomlkit.loads(pyproject_text))
    project = cast("dict[str, Any]", document.get("project", {}))
    raw_dependencies = project.get("dependencies", [])
    if not isinstance(raw_dependencies, list):
        return []
    dependencies = cast("list[object]", raw_dependencies)
    return sorted(str(dependency) for dependency in dependencies if isinstance(dependency, str))


def runtime_python_dependencies_changed(base_ref: str) -> bool:
    """Return whether project runtime Python dependencies changed."""
    old_dependencies = pyproject_runtime_dependencies(git_file_at_ref("pyproject.toml", base_ref))
    new_dependencies = pyproject_runtime_dependencies(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    return old_dependencies != new_dependencies


def changed_workspace_cargo_lock_packages(base_ref: str) -> set[CargoPackageKey]:
    """Return Cargo packages changed in the workspace relative to a base ref."""
    return changed_cargo_lock_packages(
        git_file_at_ref("Cargo.lock", base_ref),
        (ROOT / "Cargo.lock").read_text(encoding="utf-8"),
    )


def cargo_package_display(package: CargoRuntimePackage) -> str:
    """Return a stable Cargo package display string."""
    if isinstance(package, CargoPackageKey):
        return package.display
    return package


def classify_refresh(
    files: set[str],
    *,
    python_runtime_changed: bool,
    cargo_runtime_packages: Iterable[CargoRuntimePackage],
) -> Classification:
    """Classify changed dependency files."""
    if python_runtime_changed:
        return Classification(
            release_needed=True,
            label="release-needed",
            reason="[project.dependencies] changed; published Python metadata changes.",
        )
    if "Cargo.toml" in files:
        return Classification(
            release_needed=True,
            label="release-needed",
            reason="Cargo.toml changed; Rust package or dependency metadata may affect wheels.",
        )
    cargo_runtime_package_displays = sorted(
        cargo_package_display(package) for package in cargo_runtime_packages
    )
    if cargo_runtime_package_displays:
        packages = ", ".join(cargo_runtime_package_displays)
        return Classification(
            release_needed=True,
            label="release-needed",
            reason=f"Cargo.lock changed runtime/build packages: {packages}.",
        )
    if files <= {"uv.lock"}:
        return Classification(
            release_needed=False,
            label="no-release-needed",
            reason="Only Python tooling lockfile dependencies changed.",
        )
    return Classification(
        release_needed=False,
        label="no-release-needed",
        reason="No published runtime dependency changes detected.",
    )


def classify_refresh_from_changes(
    files: set[str],
    *,
    python_runtime_changed: bool,
    changed_cargo_packages: set[CargoPackageKey],
) -> Classification:
    """Classify a refresh after computing changed Cargo packages."""
    cargo_runtime_packages = {
        package
        for package in changed_cargo_packages
        if cargo_package_reaches_shipped_graph(package)
    }
    return classify_refresh(
        files,
        python_runtime_changed=python_runtime_changed,
        cargo_runtime_packages=cargo_runtime_packages,
    )


def classify_workspace(base_ref: str) -> Classification:
    """Classify the current workspace relative to a base ref."""
    files = changed_files(base_ref)
    changed_cargo_packages = (
        changed_workspace_cargo_lock_packages(base_ref)
        if "Cargo.lock" in files
        else set[CargoPackageKey]()
    )
    return classify_refresh_from_changes(
        files,
        python_runtime_changed=runtime_python_dependencies_changed(base_ref),
        changed_cargo_packages=changed_cargo_packages,
    )


def main(argv: list[str] | None = None) -> int:
    """Run dependency refresh classification."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", default="HEAD")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON with release_needed, label, and reason.",
    )
    args = parser.parse_args(argv)

    classification = classify_workspace(str(args.base_ref))
    print(classification.to_json() if args.json else classification.reason)
    emit_github_output("release-needed", str(classification.release_needed).lower())
    emit_github_output("label", classification.label)
    emit_github_output("reason", classification.reason)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
