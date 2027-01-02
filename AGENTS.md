---
kind: process
status: active
last_verified: 2027-01-02
---

# oxipng-pybind

Python bindings for the upstream Rust `oxipng` crate via PyO3 and maturin (ABI3 wheels): native `_oxipng` extension (`src/lib.rs`, `crate-type = ["cdylib", "rlib"]`), `oxipng/` package, and `_pyoxipng_compat.py` compatibility layer.

## Where truth lives

- **Standards & workflow:** [CONVENTIONS.md](CONVENTIONS.md), [CONTRIBUTING.md](CONTRIBUTING.md), [docs/process/writing-style.md](docs/process/writing-style.md).
- **Context, features & docs:** [docs/context/current-state.md](docs/context/current-state.md), [docs/features/README.md](docs/features/README.md), [docs/README.md](docs/README.md), [AGENT-PRACTICE-DOCS.md](AGENT-PRACTICE-DOCS.md).
- **Shared project guidance:** `agents/projects/oxipng-pybind.md` in `~/.agents/common`.
- **Live host/repo facts:** run `knowledge-remember index --project oxipng-pybind` (or `knowledge_index` MCP); check `Cargo.toml` / `pyproject.toml` for current crate and PyO3 versions.

## Repo-specific invariants

- **Upstream boundary:** this repo does not own PNG optimization logic — keep optimizer behavior in upstream `oxipng` unless a plan says otherwise; upstream `oxipng` is not vendored.
- **PyO3 / maturin build:** keep the Cargo `extension-module` feature for maturin builds while keeping `cargo test` working. Never run bare `python -m pytest` — run `just develop` first, then `just test` (or `uv run --no-sync --group dev pytest ...`).
- **Git & PR rules:** interactive agents must not create GitHub PRs here. Commit locally only when asked; do not push or merge without explicit user direction. PRs rebase on `master` and rebase-merge after checks pass ([CONTRIBUTING.md](CONTRIBUTING.md)).
- **No `docs/archive/`:** use Git history for retired plans, specs, and reports.

## Verification gate

- Full gate: `just ci` (run before committing); `just check` skips tool reinstalls. Run `just --list` for all recipes (`just develop`, `just test`, `just lint`, `just typecheck`, `just docs`, `just sprawl`).
