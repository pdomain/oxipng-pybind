---
kind: context
status: active
last_verified: 2026-12-31
---
# Current State

This file tracks current project state and active operational caveats that sit
outside durable process docs.

## Agent Index

- **Kind:** context
- **Status:** active
- **Read when:** starting larger changes or checking release status, active
  operational caveats, and open work.
- **Search terms:** current state, project status, release status, open work,
  active caveats.

## Shipped Release State

`oxipng-pybind` is at `10.2.1.post5`, wrapping upstream Rust `oxipng` `10.2.1`.

- `10.2.1.post5` shipped PyO3 0.30.1, `libdeflater` 1.27.1, and other Rust
  dependency updates. Building from source now requires Rust 1.88 or later.
- `10.2.1.post4` shipped the `oxipng-py` command and `python -m oxipng` entry
  point, along with C11 atomics fixes for Windows wheels and dependency updates.
- `10.2.1.post3` shipped `crc32fast` `1.5.5` and `bumpalo` `3.20.4`.
- Automatic and scheduled triggers in `.github/workflows/` are disabled
  (manual `workflow_dispatch` only), except that pushing a `v*` release tag
  starts `wheels.yml` and publishes to PyPI. Routine dependency, upstream, and
  repository health checks run locally via `just daily-check`
  (`scripts/daily_check.py`).

See the durable process docs for workflow details:

- [Dependency Health](../process/dependency-health.md)
- [GitHub Settings](../process/github-settings.md)
- [Release Artifacts](../process/release-artifacts.md)
- [Manual Release Process](../process/manual-release.md)
- [Rust oxipng updates](../process/upstream-bumps.md)

## Open Work and Known Caveats

- `oxipng-pybind-daily.timer` has been installed on `omarchy-main` since
  2026-12-28 and runs `just daily-check` each morning. See the
  [local daily checks plan](../plans/local-daily-checks.md).
- `syn` 3.0.14, a build-only dependency, is on `master` but not in a PyPI
  release. It does not need a release of its own. Every `.postN` release needs
  owner approval.
- The Rust toolchain pin stays at 1.100.1, the version local checks run on.
  Rust 1.101.0 is available.
- `just py-audit-lock` reports `pillow 13.0.0` (`GHSA-rr9w-vmjp-9cg9`), which
  has no upstream fix yet. `just daily-check` records and surfaces this
  advisory without masking unrelated audit failures.
