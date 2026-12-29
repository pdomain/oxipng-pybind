"""Read Cargo.lock changes and whether a changed package is shipped."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import tomlkit

from scripts.commands import run_captured

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True, order=True)
class CargoPackageKey:
    """Stable Cargo.lock package identity."""

    name: str
    version: str
    source: str | None = None

    @property
    def display(self) -> str:
        """Return a stable display string for reports."""
        if self.source:
            return f"{self.name}@{self.version} ({self.source})"
        return f"{self.name}@{self.version}"

    @property
    def package_spec(self) -> str:
        """Return a precise Cargo package ID spec."""
        if self.source:
            return f"{self.source}#{self.name}@{self.version}"
        return f"{self.name}@{self.version}"


def cargo_lock_package_key(package: dict[str, Any]) -> CargoPackageKey | None:
    """Return a Cargo package key for a parsed Cargo.lock package table."""
    name = package.get("name")
    version = package.get("version")
    source = package.get("source")
    if not isinstance(name, str) or not isinstance(version, str):
        return None
    return CargoPackageKey(
        name=name,
        version=version,
        source=source if isinstance(source, str) else None,
    )


def cargo_lock_packages(lock_text: str) -> dict[CargoPackageKey, dict[str, Any]]:
    """Return Cargo.lock package tables keyed by name, version, and source."""
    document = cast("dict[str, Any]", tomlkit.loads(lock_text))
    raw_packages = document.get("package", [])
    if not isinstance(raw_packages, list):
        return {}
    packages = cast("list[object]", raw_packages)
    by_key: dict[CargoPackageKey, dict[str, Any]] = {}
    for package in packages:
        if not isinstance(package, dict):
            continue
        package_data = cast("dict[str, Any]", package)
        key = cargo_lock_package_key(package_data)
        if key is not None:
            by_key[key] = package_data
    return by_key


def changed_cargo_lock_packages(old_lock: str, new_lock: str) -> set[CargoPackageKey]:
    """Return Cargo packages whose locked metadata changed."""
    old_packages = cargo_lock_packages(old_lock)
    new_packages = cargo_lock_packages(new_lock)
    package_keys = set(old_packages) | set(new_packages)
    return {key for key in package_keys if old_packages.get(key) != new_packages.get(key)}


def cargo_package_reaches_shipped_graph(package: CargoPackageKey) -> bool:
    """Return whether a Cargo package reaches this crate's normal/build graph."""
    result = run_captured(
        ["cargo", "tree", "--locked", "--edges", "normal,build", "-i", package.package_spec],
        cwd=ROOT,
    )
    if result.returncode != 0:
        return True
    return "oxipng-pybind" in result.stdout
