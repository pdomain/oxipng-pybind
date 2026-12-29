#!/usr/bin/env python3
"""Verify release wheel and sdist contents before publishing."""

from __future__ import annotations

import argparse
import configparser
import re
import tarfile
import zipfile
from pathlib import Path

EXPECTED_DISTRIBUTION = "oxipng-pybind"
EXPECTED_PACKAGE_FILES = (
    "oxipng/__init__.py",
    "oxipng/__main__.py",
    "oxipng/cli.py",
    "oxipng/_pyoxipng_compat.py",
    "oxipng/__init__.pyi",
    "oxipng/py.typed",
)
EXPECTED_EXTENSION_PACKAGE_FILES = ("_oxipng/__init__.py",)
EXPECTED_WHEEL_METADATA = ("METADATA", "WHEEL", "RECORD", "entry_points.txt")
EXPECTED_CONSOLE_SCRIPTS = {"oxipng-py": "oxipng.cli:main"}
EXPECTED_SDIST_FILES = (
    "pyproject.toml",
    "Cargo.toml",
    "Cargo.lock",
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "src/lib.rs",
    *EXPECTED_PACKAGE_FILES,
)
NATIVE_EXTENSION_BASENAME_PATTERN = re.compile(r"^_oxipng(?:[._][^/]+)?\.(?:so|pyd)$")


def check_artifacts(artifacts: list[Path]) -> list[str]:
    """Return validation errors for release artifacts."""
    if not artifacts:
        return ["no artifact paths provided"]

    errors: list[str] = []
    for artifact in artifacts:
        if not artifact.is_file():
            errors.append(f"{artifact} does not exist")
        elif artifact.suffix == ".whl":
            errors.extend(check_wheel(artifact))
        elif artifact.name.endswith(".tar.gz"):
            errors.extend(check_sdist(artifact))
        else:
            errors.append(f"{artifact.name} is not a supported release artifact")
    return errors


def check_wheel(wheel: Path) -> list[str]:
    """Return validation errors for one wheel."""
    try:
        with zipfile.ZipFile(wheel) as archive:
            names = {name for name in archive.namelist() if not name.endswith("/")}
            dist_info = find_dist_info(names)
            errors = check_wheel_metadata(wheel.name, names, dist_info)
            if dist_info is not None:
                errors.extend(check_wheel_entry_points(wheel.name, dist_info, archive, names))
    except zipfile.BadZipFile:
        return [f"{wheel.name} is not a valid wheel zip"]

    errors.extend(
        missing_file_errors(
            wheel.name,
            "package file",
            (*EXPECTED_PACKAGE_FILES, *EXPECTED_EXTENSION_PACKAGE_FILES),
            names,
        )
    )
    errors.extend(check_native_extensions(wheel.name, names))
    return errors


def check_wheel_metadata(
    wheel_name: str,
    names: set[str],
    dist_info: str | None,
) -> list[str]:
    """Return validation errors for wheel metadata files."""
    if dist_info is None:
        return [f"{wheel_name} is missing .dist-info metadata directory"]
    required = tuple(f"{dist_info}/{filename}" for filename in EXPECTED_WHEEL_METADATA)
    errors = missing_file_errors(wheel_name, "wheel metadata", required, names)
    if not has_dist_info_file(names, dist_info, "LICENSE"):
        errors.append(f"{wheel_name} is missing license file LICENSE")
    if not has_dist_info_file(names, dist_info, "THIRD_PARTY_NOTICES.md"):
        errors.append(f"{wheel_name} is missing notice file THIRD_PARTY_NOTICES.md")
    return errors


def check_wheel_entry_points(
    wheel_name: str,
    dist_info: str,
    archive: zipfile.ZipFile,
    names: set[str],
) -> list[str]:
    """Return validation errors for wheel console script entry points."""
    entry_points_path = f"{dist_info}/entry_points.txt"
    if entry_points_path not in names:
        return []

    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = lambda optionstr: optionstr  # keep option case
    try:
        raw_text = archive.read(entry_points_path).decode("utf-8")
        parser.read_string(raw_text)
    except (UnicodeDecodeError, configparser.Error):
        return [f"{wheel_name} has invalid wheel metadata {entry_points_path}"]

    if not parser.has_section("console_scripts"):
        return [f"{wheel_name} is missing [console_scripts] in {entry_points_path}"]

    scripts = dict(parser.items("console_scripts"))
    if scripts != EXPECTED_CONSOLE_SCRIPTS:
        return [f"{wheel_name} has unexpected console_scripts in {entry_points_path}"]
    return []


def missing_file_errors(
    artifact_name: str, label: str, expected_files: tuple[str, ...], names: set[str]
) -> list[str]:
    """Return errors for expected files missing from an artifact."""
    return [
        f"{artifact_name} is missing {label} {name}" for name in expected_files if name not in names
    ]


def check_native_extensions(wheel_name: str, names: set[str]) -> list[str]:
    """Return validation errors for native extension layout."""
    errors: list[str] = []
    extensions = {
        name for name in names if NATIVE_EXTENSION_BASENAME_PATTERN.match(Path(name).name)
    }
    expected_extensions = {name for name in extensions if name.rpartition("/")[0] == "_oxipng"}
    misplaced_extensions = extensions - expected_extensions
    if len(expected_extensions) != 1:
        errors.append(f"{wheel_name} must contain exactly one _oxipng package native extension")
    if misplaced_extensions:
        errors.append(
            f"{wheel_name} has native extension outside the expected _oxipng package layout"
        )
    return errors


def find_dist_info(names: set[str]) -> str | None:
    """Return the expected dist-info directory name when it is present."""
    dist_infos = {
        parent
        for parent, _, filename in (name.rpartition("/") for name in names)
        if parent.endswith(".dist-info") and filename in EXPECTED_WHEEL_METADATA
    }
    # The expected distribution sorts first; otherwise take the first name.
    return min(
        dist_infos,
        key=lambda dist_info: (
            canonicalize_distribution(dist_info.split("-", 1)[0]) != EXPECTED_DISTRIBUTION,
            dist_info,
        ),
        default=None,
    )


def has_dist_info_file(names: set[str], dist_info: str, filename: str) -> bool:
    """Return whether a named dist-info file exists directly or under licenses."""
    return not names.isdisjoint((f"{dist_info}/{filename}", f"{dist_info}/licenses/{filename}"))


def check_sdist(sdist: Path) -> list[str]:
    """Return validation errors for one source distribution."""
    try:
        with tarfile.open(sdist, "r:gz") as archive:
            names = {member.name for member in archive.getmembers() if member.isfile()}
    except tarfile.TarError:
        return [f"{sdist.name} is not a valid sdist tarball"]

    root = find_sdist_root(names)
    if root is None:
        return [f"{sdist.name} does not contain a single source root directory"]

    # Every nested file is under the single root; top-level files become "".
    relative_names = {name.partition("/")[2] for name in names}
    return missing_file_errors(sdist.name, "source file", EXPECTED_SDIST_FILES, relative_names)


def find_sdist_root(names: set[str]) -> str | None:
    """Return the single root directory used by an sdist tarball."""
    roots = {name.split("/", 1)[0] for name in names if "/" in name}
    if len(roots) != 1:
        return None
    return roots.pop()


def canonicalize_distribution(name: str) -> str:
    """Return the normalized distribution name used in package metadata."""
    return re.sub(r"[-_.]+", "-", name).lower()


def main() -> int:
    """Run release artifact validation."""
    parser = argparse.ArgumentParser()
    parser.add_argument("artifacts", nargs="*", type=Path)
    args = parser.parse_args()

    errors = check_artifacts(args.artifacts)
    if errors:
        print(*errors, sep="\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
