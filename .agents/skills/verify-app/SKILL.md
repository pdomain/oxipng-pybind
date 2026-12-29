---
name: verify-app
description: Verify the compiled oxipng-pybind Python API, oxipng-py CLI, pyoxipng compatibility layer, wheel smoke checks, and upstream CLI parity in isolated scratch directories.
---

# Verify oxipng-pybind

## Launch

Run commands from the repository root in Bash after building the editable
native extension. Set `TMPDIR` or `.env.just` `BUILD_SCRATCH_ROOT` when the
host limits `/tmp`.

```sh
set -eu
repo=$(pwd -P)
scratch=$(mktemp -d)
evidence=$(mktemp -d)
just develop
```

## Doctor

Confirm the local toolchain, compiled extension, console entry point, and
feature-doc CLI are ready.

```sh
command -v just uv cargo
"$repo/.venv/bin/python" -c 'import oxipng; assert hasattr(oxipng, "optimize")'
"$repo/.venv/bin/oxipng-py" --version
agent-practice-docs new feature probe --dry-run
```

## Drive

Run all deterministic fenced proof blocks across `docs/features/*.md` in
isolated scratch directories using the Agent Practice Builds feature runner:

```sh
python3 /mnt/work/projects/agent-practice-builds/scripts/verify_features.py \
  --repo "$repo" --strict-coverage
```

Target a single sub-feature with `--feature feat.<id>`, inspect discovered
blocks with `--list`, or pass `--json` for a machine-readable report.

To verify the release wheel artifact end to end in an offline virtual
environment, run:

```sh
just build
just smoke
```

Real PyPI or TestPyPI publishing (`wheels.yml` dispatch or pushing `v*` tags)
is never driven during local verification and is recorded as
`Unrun (destructive/external side-effect)`.

## Evidence

Keep the `verify_features.py` summary (or `--json` report) and any `just smoke`
output under `$evidence`. Record `Pass` for each `feat.<id>` whose live proof
exits `0` with the expected PNG output, JSON report, or error type. Record
`Fail` with observed stderr/stdout on mismatch, or `Unrun (<reason>)` when a
prerequisite or safety boundary prevents execution.

## Cleanup

Remove the temporary scratch directory while keeping the evidence directory.

```sh
cd "$repo"
rm -rf -- "${scratch:?}"
printf 'Verification evidence: %s\n' "$evidence"
```

## Helpers

- `just develop` rebuilds and installs the editable `_oxipng` extension.
- `just smoke` runs `scripts/smoke_wheel.py --stdlib-png` against the wheel
  built by `just build` in a fresh offline virtual environment.
- `just check-cli-parity` verifies CLI flags against the pinned upstream
  `oxipng` crate.
- `just test` runs Rust and Python tests; `just ci` runs the full repository
  gate.

## Feature-to-Source Map

Paths are relative to the repository root.

| Feature document | Source paths |
| --- | --- |
| [Command-line PNG optimization](../../../docs/features/cli-optimization.md) | `oxipng/cli.py`, `oxipng/__main__.py`, `oxipng/_cli/arguments.py`, `oxipng/_cli/chunks.py`, `oxipng/_cli/execution.py`, `oxipng/_cli/targets.py`, `oxipng/_cli/values.py` |
| [File optimization and analysis](../../../docs/features/file-optimization.md) | `oxipng/__init__.py`, `oxipng/__init__.pyi`, `src/lib.rs`, `src/optimization.rs`, `src/options.rs`, `src/options/`, `src/errors.rs` |
| [In-memory optimization and safety limits](../../../docs/features/memory-optimization.md) | `oxipng/__init__.py`, `oxipng/__init__.pyi`, `src/lib.rs`, `src/optimization.rs`, `src/options.rs`, `src/options/`, `src/python_values.rs`, `src/errors.rs` |
| [Raw pixel image encoding](../../../docs/features/raw-image.md) | `oxipng/__init__.py`, `oxipng/__init__.pyi`, `src/raw_image.rs`, `src/raw_image/`, `src/python_values.rs`, `src/errors.rs` |
| [pyoxipng compatibility layer](../../../docs/features/pyoxipng-compat.md) | `oxipng/__init__.py`, `oxipng/_pyoxipng_compat.py`, `src/raw_image.rs`, `src/raw_image/`, `src/options.rs`, `src/options/` |
| [Local packaging, smoke, and parity checks](../../../docs/features/packaging-and-smoke.md) | `justfile`, `pyproject.toml`, `Cargo.toml`, `scripts/smoke_wheel.py`, `scripts/verify_release_artifacts.py`, `scripts/scan_upstream_surface.py`, `scripts/with-build-scratch`, `scripts/clean-build-scratch` |
