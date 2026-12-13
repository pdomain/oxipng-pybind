---
kind: context
status: active
last_verified: 2026-12-12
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
- Release automation, TestPyPI rehearsals, PyPI Trusted Publishing, and
  dependency-refresh classification are live in `.github/workflows/`.

See the durable process docs for workflow details:

- [Dependency Health](../process/dependency-health.md)
- [GitHub Settings](../process/github-settings.md)
- [Release Artifacts](../process/release-artifacts.md)
- [Manual Release Process](../process/manual-release.md)
- [Rust oxipng updates](../process/upstream-bumps.md)

## Open Work and Known Caveats

No deferred release work remains from prior dependency refreshes.

- `scripts/audit_github_settings.py` does not read the active repository
  ruleset. It reports missing branch protection and required checks even though
  the ruleset enforces them. See [GitHub Settings](../process/github-settings.md)
  for the separate ruleset check and the disabled Actions pull-request
  permission.
