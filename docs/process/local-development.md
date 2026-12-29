---
kind: process
status: active
last_verified: 2026-12-28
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

## Local daily checks and systemd timer

Automatic and scheduled GitHub Actions workflows in `.github/workflows/` are
disabled (manual `workflow_dispatch` only). Routine dependency, upstream, and
repository health checks run locally:

```bash
just daily-check
```

`just daily-check` runs `python -m scripts.daily_check`, emits structured JSON
release-judgment output via `python -m scripts.classify_dependency_refresh --json`,
and files `agent-ops` briefs for division `oxipng-pybind` when action or
review is needed.

On `omarchy-main`, `systemd/oxipng-pybind-daily.service` and
`systemd/oxipng-pybind-daily.timer` schedule `just daily-check` daily at
`06:15` (with `RandomizedDelaySec=15m` and `Persistent=true`).
`scripts/install_daily_timer.sh` copies both unit files as regular `0644`
artifacts into the target directory and replaces any existing symlinks; it
never symlinks into a git working tree.

Verify the installer against a scratch prefix first (does not touch
`~/.config/systemd/user`):

```bash
scripts/install_daily_timer.sh --prefix /path/to/scratch/prefix
```

Scratch-prefix verification passed in `b-20261228-0032-9a07` (commit
`8ca06d6ca0248fba5411d91e2db8bb44ccc42921`): copied `0644` regular files,
replaced symlinks, rejected `--enable` with `--prefix` (exit 2), and passed
`systemd-analyze verify --user` (exit 0).

The timer has been installed on `omarchy-main` since 2026-12-28. The installed
units are copies, so rerun the installer after changing either file. A live
install requires owner approval:

```bash
scripts/install_daily_timer.sh --enable
```

To roll back a live timer installation:

```bash
systemctl --user disable --now oxipng-pybind-daily.timer
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/oxipng-pybind-daily.service" \
      "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/oxipng-pybind-daily.timer"
systemctl --user daemon-reload
```
