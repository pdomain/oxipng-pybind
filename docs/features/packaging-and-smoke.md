---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human, llm]
surfaces: [cli]
---
# Local Packaging, Smoke, and Parity Checks

## Agent Index

- **Kind:** feature
- **Status:** active
- **Read when:** running local wheel smoke checks, upstream CLI parity checks,
  or build scratch cleanup in an `oxipng-pybind` checkout.

## Sub-features

- `feat.build-and-smoke` (`human, llm` / `cli`) Smoke-test the compiled `oxipng` extension end to end and verify release wheel and sdist recipes exist.
- `feat.cli-parity-and-clean` (`human, llm` / `cli`) Check CLI flag parity against the pinned upstream `oxipng` crate and reclaim completed scratch runs cleanly.

## How to get to it

Run `just` recipes from the repository root after `just setup`:
`just build`, `just smoke`, `just check-cli-parity`, and `just clean`.

## Driving it

- `just build` builds the release ABI3 wheel and sdist into `dist/` and verifies
  their metadata and contents. `just smoke` installs that wheel into an isolated
  offline virtual environment and runs `scripts/smoke_wheel.py --stdlib-png`.
- `just check-cli-parity` compares the tracked manifest against the pinned
  upstream `oxipng` crate's `src/cli.rs` in Cargo's registry cache.
- `just clean` removes local caches, build outputs, and idle scratch runs owned
  by `oxipng-pybind` under `BUILD_SCRATCH_ROOT`.

```sh verify feat.build-and-smoke
"$REPO_ROOT/.venv/bin/python" -I "$REPO_ROOT/scripts/smoke_wheel.py" --allow-editable --stdlib-png
just --justfile "$REPO_ROOT/justfile" --show build | grep -Fq "release-artifacts"
just --justfile "$REPO_ROOT/justfile" --show smoke | grep -Fq "smoke_wheel.py"
```

```sh verify feat.cli-parity-and-clean
just --justfile "$REPO_ROOT/justfile" --working-directory "$REPO_ROOT" check-cli-parity
scratch="$SCRATCH_DIR/scratch-root"
mkdir -p "$scratch"
run_dir=$(BUILD_SCRATCH_ROOT="$scratch" "$REPO_ROOT/scripts/with-build-scratch" sh -c 'printf "%s\n" "$TMPDIR"')
test -d "$run_dir"
BUILD_SCRATCH_ROOT="$scratch" "$REPO_ROOT/scripts/clean-build-scratch" oxipng-pybind
test ! -e "$run_dir"
```

## Gotchas

- `just smoke` expects a single built wheel in `dist/`; run `just build` before
  `just smoke` in a fresh checkout.
- `just check-cli-parity` reads the pinned `oxipng` crate from Cargo's local
  registry cache (`~/.cargo/registry/src`), which is populated by `just setup`
  or `cargo test`.
- `just clean` also clears `.cache/`, including the pre-commit environment; the
  next `just pre-commit-check` recreates it.
