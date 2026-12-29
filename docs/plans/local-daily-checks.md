---
kind: plan
status: implemented
last_verified: 2026-12-28
---
# Local Daily Checks Plan

This plan implements `h-20261226-1548-6fe2` Item 2. It replaces scheduled
GitHub Actions automation with a local daily check on `omarchy-main`.

Owner order `h-20261226-1548-6fe2` approves adding `scripts/daily_check.py` and
the `oxipng-pybind-daily.timer` user unit.

## Agent Index

- **Kind:** plan
- **Status:** implemented
- **Read when:** implementing or reviewing the move from GitHub Actions to
  local daily checks, `scripts/daily_check.py`, `just daily-check`, or
  `oxipng-pybind-daily.timer`.
- **Search terms:** local daily checks, daily_check.py, just daily-check,
  oxipng-pybind-daily.timer, disable GitHub Actions, h-20261226-1548-6fe2,
  classify_dependency_refresh.

## Goal

Move routine dependency, upstream, and repository health checks off GitHub
Actions onto `omarchy-main`:

- Disable scheduled and automatic GitHub Actions workflows in
  `.github/workflows/`.
- Add `scripts/daily_check.py` and a `just daily-check` recipe that run local
  checks, reuse `scripts/classify_dependency_refresh.py` to emit a JSON
  release-judgment verdict, and surface actionable findings through
  `agent-ops brief add`.
- Package a `systemd` user timer (`oxipng-pybind-daily.timer`) and service
  (`oxipng-pybind-daily.service`) with a scratch-prefix install test before the
  owner-gated live install on `omarchy-main`.

## Architecture

The local daily flow has four parts:

1. **Workflow disablement** — Remove `schedule`, `push`, and `pull_request`
   triggers (or disable workflows via GitHub Actions policy) across
   `.github/workflows/` (`api-matrix.yml`, `ci.yml`, `dependency-health.yml`,
   `release-tag.yml`, `retry-failed-checks.yml`, `upstream-bump.yml`,
   `wheels.yml`) so routine runs do not execute on GitHub runners. Update
   workflow policy tests to match the disabled state.
2. **Release-judgment JSON output** — Extend
   `scripts/classify_dependency_refresh.py` with a `--json` flag (or reusable
   helper) that returns `release_needed`, `label`, and `reason` as structured
   JSON alongside existing CLI behavior.
3. **Local daily runner** — `scripts/daily_check.py` runs in an isolated scratch
   worktree or clean checkout, checks upstream `oxipng` and dependency
   freshness, runs `scripts/classify_dependency_refresh.py` for the JSON
   release-judgment verdict, runs local verification gates, and files an
   `agent-ops` brief for division `oxipng-pybind` when action or owner review
   is needed. `just daily-check` wraps this script.
4. **Systemd user timer on `omarchy-main`** — Ship
   `oxipng-pybind-daily.service`, `oxipng-pybind-daily.timer`, and an installer
   that copies built/static unit files into the target prefix (never symlinks
   into the git working tree). Verify the installer against a scratch prefix
   first; live installation to `~/.config/systemd/user` remains owner-gated.

See [Dependency Health](../process/dependency-health.md) and
[Rust oxipng updates](../process/upstream-bumps.md) for the upstream and
dependency rules this runner preserves.

## Tech Stack

- Python 3.10+ (`uv`, `ruff`, `basedpyright`, `pytest`) for
  `scripts/daily_check.py` and `scripts/classify_dependency_refresh.py`.
- `just` (`justfile`) for the `daily-check` recipe.
- `systemd --user` (`oxipng-pybind-daily.timer` and
  `oxipng-pybind-daily.service`) on `omarchy-main`.
- `agent-ops brief add` for surfacing JSON release-judgment verdicts and
  failures to `oxipng-pybind:ovr`.

## Global Constraints

- **Owner approval boundary:** `h-20261226-1548-6fe2` approves creating
  `scripts/daily_check.py` and `oxipng-pybind-daily.timer`. Live host
  installation into `~/.config/systemd/user` still requires a passing
  scratch-prefix install receipt and explicit owner approval.
- **No working-tree symlinks:** Installed systemd units and helper scripts must
  be copied artifacts, never symlinks into a git checkout.
- **Sprawl and module ownership:** Keep new script code within
  `scripts-dependencies` or `scripts` budgets in `agent-practice-sprawl.toml`
  and update `tests.dependencies` / `tests.repo-policy` as needed.
- **Known audit caveat:** `just py-audit-lock` currently reports
  `pillow 13.0.0` (`GHSA-rr9w-vmjp-9cg9`), which has no upstream fix yet.
  Daily checks must record and surface this advisory without masking unrelated
  audit failures.
- **Local-only verification:** Do not push, merge, or open GitHub PRs from
  worker sessions.

## Complexity budget

| item | budget | planned | over by | reason |
| --- | --- | --- | --- | --- |
| new modules or packages | 0 | 0 | 0 | Fits existing `scripts-dependencies`, `tests.dependencies`, and `tests.repo-policy` modules |
| new external services or daemons | 0 | 1 | 1 | `oxipng-pybind-daily.timer` on `omarchy-main` approved by `h-20261226-1548-6fe2` |
| new protocols or wire formats | 0 | 0 | 0 | Reuses JSON stdout from `scripts/classify_dependency_refresh.py` and `agent-ops brief add` |
| new abstraction layers or wrappers around a framework | 0 | 0 | 0 | Calls existing `just`, `uv`, `cargo`, and `systemd` tools directly |
| new lines | 550 | 470 | 0 | Bounded local runner, classifier `--json` flag, systemd units, installer, and tests |

Owner approved over-budget items: 2026-12-26: "h-20261226-1548-6fe2 Item 2 approves oxipng-pybind-daily.timer and scripts/daily_check.py on omarchy-main"

## Library search

not needed: this plan reuses `scripts/classify_dependency_refresh.py`, Python
stdlib, `just`, `systemd --user` timers on `omarchy-main`, and the installed
`agent-ops brief add` CLI, with zero new third-party dependencies.

## Units

| id | title | modules | depends_on | skeleton | check |
| --- | --- | --- | --- | --- | --- |
| U1 | Disable GitHub Actions workflows | tests.repo-policy | none | no | `just test tests/repo_policy/test_workflow_automation_policy.py tests/repo_policy/test_workflow_release_policy.py tests/repo_policy/test_workflow_security.py -q` |
| U2 | Add JSON verdict mode to dependency classifier | scripts-dependencies, tests.dependencies | none | yes | `just test tests/test_dependency_refresh_classification.py tests/test_cli.py -q` |
| U3 | Add local daily check script and just recipe | scripts-dependencies, tests.dependencies, tests.repo-policy | U2 | no | `just test tests/test_daily_check.py tests/repo_policy/test_justfile.py tests/test_cli.py -q` |
| U4 | Add systemd timer units and scratch-prefix install test | tests.repo-policy | U3 | no | `just test tests/test_install_daily_timer.py -q` |
| U5 | Update process docs and file live-install decision brief | | U1, U3, U4 | no | `just docs && agent-practice-sprawl check --strict --no-update` |

### Unit 1 (U1): Disable GitHub Actions Workflows

- **Depends on:** none
- **File scope:**
  - `.github/workflows/api-matrix.yml`
  - `.github/workflows/ci.yml`
  - `.github/workflows/dependency-health.yml`
  - `.github/workflows/release-tag.yml`
  - `.github/workflows/retry-failed-checks.yml`
  - `.github/workflows/upstream-bump.yml`
  - `.github/workflows/wheels.yml`
  - `tests/repo_policy/test_workflow_automation_policy.py`
  - `tests/repo_policy/test_workflow_release_policy.py`
  - `tests/repo_policy/test_workflow_security.py`
- **Deliverable:** Disable automatic and scheduled GitHub Actions triggers
  across the workflow files and update the workflow policy tests to enforce the
  disabled state.

### Unit 2: JSON Verdict Mode in Dependency Classifier

- **Depends on:** none
- **File scope:**
  - `scripts/classify_dependency_refresh.py`
  - `tests/test_dependency_refresh_classification.py`
- **Deliverable:** Add structured JSON output (`--json`) to
  `scripts/classify_dependency_refresh.py` returning `release_needed`, `label`,
  and `reason` while preserving existing text and `GITHUB_OUTPUT` behavior.

### Unit 3: Local Daily Check Script and Just Recipe

- **Depends on:** Unit 2
- **File scope:**
  - `scripts/daily_check.py`
  - `justfile`
  - `agent-practice-sprawl.toml`
  - `tests/test_daily_check.py`
  - `tests/repo_policy/test_justfile.py`
- **Deliverable:** Implement `scripts/daily_check.py` and `just daily-check`.
  Reuse `scripts/classify_dependency_refresh.py --json` for release-judgment
  verdicts, handle the `pillow 13.0.0` (`GHSA-rr9w-vmjp-9cg9`) advisory
  transparently, and emit structured `agent-ops brief add` summaries for
  division `oxipng-pybind`.

### Unit 4: Systemd Timer Units and Scratch-Prefix Install Test

- **Depends on:** Unit 3
- **File scope:**
  - `systemd/oxipng-pybind-daily.service`
  - `systemd/oxipng-pybind-daily.timer`
  - `scripts/install_daily_timer.sh`
  - `tests/test_install_daily_timer.py`
- **Deliverable:** Add the `oxipng-pybind-daily.timer` and
  `oxipng-pybind-daily.service` units plus a copy-based installer script. Prove
  installation into a scratch prefix (verifying copied files, permissions, and
  `systemd-analyze verify` where available) without touching
  `~/.config/systemd/user`.

### Unit 5: Docs Update and Owner-Gated Live Install Handoff

- **Depends on:** Unit 1, Unit 3, Unit 4
- **File scope:**
  - `docs/context/current-state.md`
  - `docs/process/dependency-health.md`
  - `docs/process/local-development.md`
- **Deliverable:** Document the disabled GitHub Actions state, `just
  daily-check`, and the timer install/rollback steps. File a decision brief
  with the scratch-prefix install receipt requesting owner approval for the
  live `omarchy-main` timer install.
