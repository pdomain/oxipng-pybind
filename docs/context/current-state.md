---
kind: context
status: active
last_verified: 2026-12-27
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

`oxipng-pybind` is at `10.2.1.post4`, wrapping upstream Rust `oxipng` `10.2.1`.

- `10.2.1.post4` shipped the `oxipng-py` command and `python -m oxipng` entry
  point, along with C11 atomics fixes for Windows wheels and dependency updates.
- `10.2.1.post3` shipped `crc32fast` `1.5.5` and `bumpalo` `3.20.4`.
- Automatic and scheduled triggers in `.github/workflows/` are disabled
  (manual `workflow_dispatch` only). Routine dependency, upstream, and
  repository health checks run locally via `just daily-check`
  (`scripts/daily_check.py`).

See the durable process docs for workflow details:

- [Dependency Health](../process/dependency-health.md)
- [GitHub Settings](../process/github-settings.md)
- [Release Artifacts](../process/release-artifacts.md)
- [Manual Release Process](../process/manual-release.md)
- [Rust oxipng updates](../process/upstream-bumps.md)

## Open Work and Known Caveats

No deferred release work remains from prior dependency refreshes.

- Live installation of `oxipng-pybind-daily.timer` and
  `oxipng-pybind-daily.service` on `omarchy-main` is pending owner approval.
  The copy-based installer passed its scratch-prefix install verification in
  `b-20261228-0032-9a07` (commit `8ca06d6ca0248fba5411d91e2db8bb44ccc42921`).
- `just py-audit-lock` reports `pillow 13.0.0` (`GHSA-rr9w-vmjp-9cg9`), which
  has no upstream fix yet. `just daily-check` records and surfaces this
  advisory without masking unrelated audit failures.
- `scripts/audit_github_settings.py` does not read the active repository
  ruleset. It reports missing branch protection and required checks even though
  the ruleset enforces them. See [GitHub Settings](../process/github-settings.md)
  for the separate ruleset check and the disabled Actions pull-request
  permission.
