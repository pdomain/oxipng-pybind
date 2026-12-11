---
kind: process
status: active
last_verified: 2026-12-10
---
# Local Development

Run setup before local work:

```bash
just setup
```

If `rustup` is missing, setup runs the official Rustup installer as a developer
convenience.

GitHub workflows install Rust with `dtolnay/rust-toolchain` and `just` with
`taiki-e/install-action` before running their `just` recipes, so CI does not
depend on that local installer path.

## What just setup does

`just setup` installs the Rust and `cargo-deny` versions pinned in the
[`justfile`](../../justfile). It also:

- checks `uv.lock`
- syncs locked Python dependencies
- builds the editable native extension
- installs pre-commit hooks

Pre-commit tooling uses a separate Python 3.13 environment in
`.cache/pre-commit`. The project environment keeps its selected Python
version, including Python 3.10.

Hook installation is skipped in worktrees and when `core.hooksPath` is set.
Use `just pre-commit-check` to run the hooks in either case.

See the [`setup` recipe](../../justfile) for the exact commands.

## Rebuilding the extension after Rust changes

Rebuild the compiled `_oxipng` extension after any Rust change, since
`oxipng-pybind` imports it:

```bash
just develop
```

Run focused Python tests through `just test` or with `--no-sync` after that
rebuild:

```bash
just test tests/test_optimize_memory_api.py -q
```

Keep `--no-sync` when invoking pytest directly through `uv run`. Without it,
`uv run --group dev` can resync the environment and leave Python importing an
older `_oxipng` extension.

That stale import usually shows up as an `ImportError` for a symbol that
exists in current source.

## Choosing a test recipe

Use `just test-py` for the normal Python test gate. It rebuilds the extension
and runs pytest with `--no-sync`, branch coverage, `pytest-xdist`, and
`--cov-fail-under=60`.

Use `just coverage` when you need the same coverage gate plus an HTML report in
`htmlcov/`.

Use `just check` for the full local verification gate without reinstalling
dependencies. It runs formatting, pre-commit, lint, dependency audits, notices,
typecheck, [CLI parity](upstream-bumps.md#checking-cli-parity-locally), tests,
release artifact checks, docs, and Sprawl. Use `just ci` to run `setup-env`
followed by `just check`.

## Optional build scratch routing

To keep temporary test and build files off `/tmp`, set `BUILD_SCRATCH_ROOT` in
an ignored `.env.just` file at the repo root:

```ini
BUILD_SCRATCH_ROOT=/path/to/writable/scratch
```

Run `just install-worktree-hook` once per clone so Git copies `.env.just` into
new worktrees automatically. Run `just clean` to remove local caches, build
artifacts, and completed scratch runs for `oxipng-pybind`.
