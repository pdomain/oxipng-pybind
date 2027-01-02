# oxipng-pybind task runner. `just` lists the recipes; `just ci` is the full gate.

set shell := ["bash", "-euo", "pipefail", "-c"]
set dotenv-filename := ".env.just"
set positional-arguments

export PATH := env('HOME', '') + "/.cargo/bin:" + env('PATH', '')

RUST_VERSION := "1.100.1"
CARGO_DENY_VERSION := "0.22.3"
REFRESH_BRANCH := "automation/dependency-refresh"

# List available recipes.
default:
    @just --list --unsorted

_wait-cpu:
    @if command -v wait-for-cpu >/dev/null 2>&1; then wait-for-cpu; fi

# Install rustup, Rust toolchain, and cargo-deny if missing.
bootstrap-rust:
    #!/usr/bin/env bash
    set -euo pipefail
    if ! command -v rustup >/dev/null 2>&1; then
        echo "Installing rustup"
        curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain none
    fi
    rustup toolchain install "{{ RUST_VERSION }}" --profile minimal --component rustfmt --component clippy
    rustup default "{{ RUST_VERSION }}"
    if ! command -v cargo-deny >/dev/null 2>&1 || ! cargo-deny --version | grep -Fqx "cargo-deny {{ CARGO_DENY_VERSION }}"; then
        cargo install --locked cargo-deny --version "{{ CARGO_DENY_VERSION }}"
    fi

# Install toolchains, sync deps, and build editable extension (no hook install).
setup-env: bootstrap-rust
    uv lock --check
    uv sync --locked --group dev --reinstall
    "{{ just_executable() }}" develop

# Sync locked pre-commit tooling on Python 3.13.
pre-commit-env:
    mkdir -p .cache
    touch .cache/.nobackup
    UV_PROJECT_ENVIRONMENT="$PWD/.cache/pre-commit" uv sync --locked --python 3.13 --only-group lint
    touch "$PWD/.cache/pre-commit/.nobackup"

# Install pre-commit hooks (skipped silently when core.hooksPath is set or git worktree).
setup-hooks: pre-commit-env
    #!/usr/bin/env bash
    set -euo pipefail
    if git config --get core.hooksPath >/dev/null 2>&1 || [ -f .git ]; then
        echo "Note: core.hooksPath is set or git worktree; skipping pre-commit hook install (hooks run via just pre-commit-check)"
    else
        uv run --no-project --python "$PWD/.cache/pre-commit/bin/python" "$PWD/.cache/pre-commit/bin/pre-commit" install --install-hooks
        uv run --no-project --python "$PWD/.cache/pre-commit/bin/python" "$PWD/.cache/pre-commit/bin/pre-commit" install --hook-type commit-msg
    fi

# Install toolchains, sync deps, build editable extension, and install pre-commit hooks.
setup: setup-env setup-hooks

# Build and install the editable extension.
develop:
    scripts/with-build-scratch uv run --group dev maturin develop

# agent-practice-builds: pytest
[doc("Run all tests (Rust + Python), or pass pytest options/paths for focused Python tests.")]
test *args: _wait-cpu
    #!/usr/bin/env bash
    set -euo pipefail
    if [ "$#" -eq 0 ]; then
        "{{ just_executable() }}" test-rust
        "{{ just_executable() }}" test-py
    else
        exec scripts/with-build-scratch uv run --no-sync --group dev pytest "$@"
    fi

# Run Rust tests (skipped when no Rust tests exist).
test-rust:
    #!/usr/bin/env bash
    set -euo pipefail
    if find src tests -name '*.rs' -type f 2>/dev/null | xargs -r grep -qE '#\[(tokio::)?test\]|#\[cfg\(test\)\]'; then
        scripts/with-build-scratch cargo test
    else
        echo "No Rust tests found; skipping cargo test."
    fi

# Run Python tests against editable extension (pass pytest args for a focused run).
test-py *args:
    #!/usr/bin/env bash
    set -euo pipefail
    venv="${UV_PROJECT_ENVIRONMENT:-.venv}"
    ext=""
    for candidate in "$venv"/lib/python*/site-packages/_oxipng/_oxipng*.so "$venv"/Lib/site-packages/_oxipng/_oxipng*.pyd; do
        if [ -f "$candidate" ]; then
            ext="$candidate"
            break
        fi
    done
    if [ -z "$ext" ] || [ Cargo.toml -nt "$ext" ] || [ Cargo.lock -nt "$ext" ] || [ -n "$(find src -type f -newer "$ext" -print -quit)" ]; then
        scripts/with-build-scratch uv run --group dev maturin develop --quiet
    fi
    if [ "$#" -eq 0 ]; then
        exec scripts/with-build-scratch uv run --no-sync --group dev pytest -v -ra -n auto -m "not slow" --cov=oxipng --cov=scripts --cov-branch --cov-report=term-missing:skip-covered --cov-fail-under=60
    else
        exec scripts/with-build-scratch uv run --no-sync --group dev pytest "$@"
    fi

# Run slow Python tests (excluded from fast test-py, mandatory in check/ci).
test-slow:
    #!/usr/bin/env bash
    set -euo pipefail
    exec scripts/with-build-scratch uv run --no-sync --group dev pytest -v -ra -n auto -m slow

# Run pytest with branch coverage and HTML report.
coverage:
    scripts/with-build-scratch uv run --group dev maturin develop --quiet
    scripts/with-build-scratch uv run --no-sync --group dev pytest --cov=oxipng --cov=scripts --cov-branch --cov-report=term-missing --cov-report=html --cov-fail-under=60

# Run focused public API tests on all supported Python versions.
api-matrix:
    #!/usr/bin/env bash
    set -euo pipefail
    set -- scripts/with-build-scratch
    if command -v wait-for-cpu >/dev/null 2>&1; then
        set -- wait-for-cpu -- "$@"
    fi
    printf '%s\n' 3.10 3.11 3.12 3.13 3.14 | xargs -P 5 -I {} "$@" sh -ec '
        case "{}" in 3.10) features=abi3-py310 ;; *) features=abi3-py311 ;; esac
        export UV_PROJECT_ENVIRONMENT=.cache/venv-api-{} UV_PYTHON={} CARGO_TARGET_DIR=target/api-matrix-{}
        uv sync --locked --group dev
        uv run --locked --group dev maturin develop --no-default-features --features "$features"
        uv run --no-sync --group dev pytest tests/test_api_surface.py tests/test_cli.py tests/test_optimize_file_api.py tests/test_optimize_memory_api.py tests/test_option_validation.py tests/test_pyoxipng_compat.py tests/test_raw_image_api.py -v -ra
    '

# Run all lint checks.
lint: rust-lint py-lint md-lint

# Apply automatic lint fixes.
lint-fix: rust-lint-fix py-lint-fix md-lint-fix

# Run cargo clippy.
rust-lint:
    scripts/with-build-scratch cargo clippy --workspace --all-targets -- -D warnings

# Run cargo clippy --fix.
rust-lint-fix:
    scripts/with-build-scratch cargo clippy --workspace --all-targets --fix --allow-dirty --allow-staged -- -D warnings

# Run ruff check.
py-lint:
    uv run --group dev ruff check .

# Run ruff format and ruff check --fix.
py-lint-fix:
    uv run --group dev ruff format
    uv run --group dev ruff check --fix .

# Run markdownlint via pre-commit.
md-lint: pre-commit-env
    uv run --no-project --python "$PWD/.cache/pre-commit/bin/python" "$PWD/.cache/pre-commit/bin/pre-commit" run markdownlint-cli2 --all-files

# Run markdownlint auto-fix via pre-commit.
md-lint-fix: pre-commit-env
    uv run --no-project --python "$PWD/.cache/pre-commit/bin/python" "$PWD/.cache/pre-commit/bin/pre-commit" run markdownlint-cli2-fix --hook-stage manual --all-files

# Format Rust, Python, and justfile, then run lint.
format:
    cargo fmt --all
    uv run --group dev ruff format
    "{{ just_executable() }}" --unstable --fmt
    "{{ just_executable() }}" lint

# Check Rust, Python, and justfile formatting without writes.
format-check:
    cargo fmt --all -- --check
    uv run --group dev ruff format --check .
    "{{ just_executable() }}" --unstable --fmt --check

# Run basedpyright.
typecheck: _wait-cpu
    uv run --group dev basedpyright

# Run cargo deny.
rust-deny:
    cargo deny check

# Audit locked Python dependency set for known vulnerabilities.
# Temporary ignore for dev-only pillow 13.0.0 GHSA-rr9w-vmjp-9cg9 (no upstream fix yet); remove once fixed.
py-audit-lock:
    uv audit --locked --ignore-until-fixed GHSA-rr9w-vmjp-9cg9

# Flag dependency overrides the natural resolution no longer needs.
override-audit:
    uv run --no-sync --group dev python -m scripts.audit_dependency_overrides

# Run Rust and Python dependency vulnerability checks.
dependency-audit: rust-deny py-audit-lock

# Regenerate third-party notices.
third-party-notices:
    uv run --group dev python -m scripts.generate_third_party_notices --write

# Check third-party notices for drift.
third-party-notices-check:
    uv run --group dev python -m scripts.generate_third_party_notices --check

# Refresh lockfiles, then run audits and full CI.
dependency-refresh-check:
    uv lock --upgrade
    cargo update
    uv sync --locked --group dev
    "{{ just_executable() }}" develop
    "{{ just_executable() }}" dependency-audit
    "{{ just_executable() }}" ci

# Run local daily dependency, upstream, and health checks.
daily-check *args: _wait-cpu
    uv run --no-sync --group dev python -m scripts.daily_check "$@"

# Refresh reviewed GitHub Action pins and sync the allowlist for local sign-off.
refresh-actions:
    uv run --locked --group dev python -m scripts.update_github_actions --sync-reviewed-refs
    uv run --no-sync --group dev pytest tests/repo_policy/test_workflow_security.py tests/test_update_github_actions.py tests/repo_policy/test_justfile.py -q

# Rebase the dependency-refresh PR on master, sync pins, run CI, and push; prints the merge command.
accept-refresh-pr:
    #!/usr/bin/env bash
    set -euo pipefail
    git diff --quiet && git diff --cached --quiet || { echo "Working tree not clean; commit or stash first."; exit 1; }
    git fetch origin "{{ REFRESH_BRANCH }}" master
    git checkout -B "{{ REFRESH_BRANCH }}" "origin/{{ REFRESH_BRANCH }}"
    git rebase origin/master
    uv run --locked --group dev python -m scripts.update_github_actions --sync-reviewed-refs
    git diff --quiet || git commit -am "test(workflows): approve reviewed action refs for dependency refresh"
    "{{ just_executable() }}" ci
    git push --force-with-lease origin "{{ REFRESH_BRANCH }}"
    pr=$(gh pr list --head "{{ REFRESH_BRANCH }}" --state open --json number --jq '.[0].number')
    echo ""
    echo "PR #$pr is green and ready. Review the changelog links above, then merge with:"
    echo "  gh pr merge $pr --rebase"

# Run all pre-commit hooks.
pre-commit-check: pre-commit-env
    uv run --no-project --python "$PWD/.cache/pre-commit/bin/python" "$PWD/.cache/pre-commit/bin/pre-commit" run --all-files

# Build and verify release artifacts.
build: release-artifacts

# Build and verify a clean local wheel and source distribution.
release-artifacts:
    rm -f dist/*.whl dist/*.tar.gz
    "{{ just_executable() }}" wheel
    "{{ just_executable() }}" sdist
    "{{ just_executable() }}" verify-release-artifacts

# Build optimized Python wheel.
wheel:
    mkdir -p dist
    scripts/with-build-scratch uv run --locked --group dev maturin build --release --locked --out dist

# Build Python source distribution.
sdist:
    mkdir -p dist
    scripts/with-build-scratch uv run --locked --group dev maturin sdist --out dist

# Verify local wheel and source distribution contents.
verify-release-artifacts:
    uv run --locked --group dev python scripts/verify_release_artifacts.py dist/*.whl dist/*.tar.gz

# Smoke-test the wheel from just build in an isolated environment.
smoke:
    #!/usr/bin/env bash
    set -euo pipefail
    scripts/with-build-scratch sh -es <<'SH'
        set -- "$PWD"/dist/*.whl
        if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
            echo "Run just build to produce a single wheel in dist/." >&2
            exit 1
        fi
        project_python=$(uv run --no-sync python -c "import sys; print(sys.executable)")
        smoke_dir=$(mktemp -d)
        trap 'rm -rf "$smoke_dir"' EXIT
        unset PYTHONPATH PYTHONHOME
        smoke_env="$smoke_dir/venv"
        uv venv --offline --python "$project_python" "$smoke_env"
        uv pip install --offline --no-deps --no-cache --link-mode copy --python "$smoke_env" "$1"
        uv run --no-project --offline --python "$smoke_env" --directory "$smoke_dir" \
            python -I "$PWD/scripts/smoke_wheel.py" --stdlib-png
    SH

# Check indexed documentation with Agent Practice Docs.
docs:
    #!/usr/bin/env bash
    set -euo pipefail
    if ! command -v agent-practice-docs >/dev/null 2>&1; then
        if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
            echo "agent-practice-docs not installed on GitHub Actions runner; skipping"
            exit 0
        fi
        echo "install agent-practice-docs" >&2
        exit 1
    fi
    agent-practice-docs check --strict

# Compare current code against the Agent Practice Sprawl baseline.
sprawl *args:
    #!/usr/bin/env bash
    set -euo pipefail
    if ! command -v agent-practice-sprawl >/dev/null 2>&1; then
        if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
            echo "agent-practice-sprawl not installed on GitHub Actions runner; skipping"
            exit 0
        fi
        echo "install agent-practice-sprawl" >&2
        exit 1
    fi
    agent-practice-sprawl check --no-update "$@"

sprawl-audit *args:
    #!/usr/bin/env bash
    set -euo pipefail
    agent-practice-sprawl audit "$@"

# Check Agent Practice Sprawl performance budgets against the committed baseline.
sprawl-perf *args:
    #!/usr/bin/env bash
    set -euo pipefail
    if ! command -v agent-practice-sprawl >/dev/null 2>&1; then
        if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
            echo "agent-practice-sprawl not installed on GitHub Actions runner; skipping"
            exit 0
        fi
        echo "install agent-practice-sprawl" >&2
        exit 1
    fi
    if [ "$#" -eq 0 ]; then
        exec agent-practice-sprawl perf --no-update --name cli-batch-optimize
    fi
    exec agent-practice-sprawl perf --no-update "$@"

# Run optional Linux x86_64 Valgrind callgrind native instruction budgets (skips on other platforms or if valgrind is absent).
sprawl-perf-native: _wait-cpu
    #!/usr/bin/env bash
    set -euo pipefail
    if [ "$(uname -s)" != "Linux" ] || [ "$(uname -m)" != "x86_64" ]; then
        echo "sprawl-perf-native requires Linux x86_64 (baseline is arch/libc/Python-pinned); skipping"
        exit 0
    fi
    if ! command -v valgrind >/dev/null 2>&1; then
        echo "valgrind not installed; skipping native instruction budget"
        exit 0
    fi
    if ! command -v agent-practice-sprawl >/dev/null 2>&1; then
        if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
            echo "agent-practice-sprawl not installed on GitHub Actions runner; skipping"
            exit 0
        fi
        echo "install agent-practice-sprawl" >&2
        exit 1
    fi
    scripts/with-build-scratch uv run --group dev maturin develop --release --quiet
    exec agent-practice-sprawl perf --no-update --name native-optimize

# Copy .env.just into each new git worktree of this checkout (idempotent).
install-worktree-hook:
    #!/usr/bin/env bash
    set -euo pipefail
    cmd='m=$(git worktree list --porcelain | sed -n "1s/^worktree //p"); f="$m/scripts/copy-build-scratch-env"; test ! -f "$f" || sh "$f"'
    git config --local hook.build-scratch-env.command "$cmd"
    git config --local --replace-all hook.build-scratch-env.event post-checkout

# Remove generated caches, build artifacts, and completed build scratch runs.
clean:
    find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
    find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
    find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
    find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
    rm -rf build/ dist/ htmlcov/ target/wheels/ 2>/dev/null || true
    "{{ just_executable() }}" clean-cache
    scripts/clean-build-scratch oxipng-pybind

# Remove project cache.
clean-cache:
    rm -rf .cache/ 2>/dev/null || true

# Remove virtual environment.
remove-venv:
    rm -rf .venv

# Rebuild local environment.
reset: clean remove-venv setup

# Upgrade Python and Rust lockfiles.
upgrade-deps:
    uv lock --upgrade
    cargo update
    uv sync --group dev
    scripts/with-build-scratch uv run --group dev maturin develop

# Compare the CLI manifest with the pinned upstream crate in Cargo's registry.
check-cli-parity:
    uv run --no-sync --group dev python -m scripts.scan_upstream_surface --check-cli

# Run the full local verification gate.
check: _wait-cpu format-check pre-commit-check lint rust-deny py-audit-lock third-party-notices-check typecheck check-cli-parity test test-slow build smoke docs sprawl sprawl-perf

# Run full CI (environment setup plus all verification gates).
ci: _wait-cpu setup-env check

# Audit tests for structural smells and speed hazards.
test-audit *args:
    #!/bin/sh
    set -eu
    command -v audit-tests >/dev/null 2>&1 || {
        printf '%s\n' 'audit-tests not found on PATH; install agent-practice-builds' >&2
        exit 1
    }
    if [ "$#" -eq 0 ]; then set -- tests; fi
    exec audit-tests "$@"
