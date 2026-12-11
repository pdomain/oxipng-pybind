---
kind: usage
status: active
last_verified: 2026-12-10
---
# Contributing

This project is a Python wrapper around upstream Rust `oxipng`. It aims to be
a drop-in replacement for `pyoxipng`, with a stable Python API. Thanks for
helping improve it.

## Read these docs first

Read these files before you start:

- [README](README.md)
- [Conventions](CONVENTIONS.md)
- [Docs index](docs/README.md)

`AGENTS.md` holds the shared guidance for AI coding agents. `CLAUDE.md` links
to it.

When writing docs or user-facing text, also read
[Writing Style](docs/process/writing-style.md).

Check [Unfinished Work](docs/plans/unfinished-work.md) before large changes.

## Set up the project

Run setup before local work:

```bash
just setup
```

See [Local Development](docs/process/local-development.md) for setup details,
editable extension rules, and focused test commands.

## Run checks locally

Use `just` recipes when possible. Run focused checks while you work, then run
the full CI gate before review:

```bash
just ci
```

Do not use bare `python -m pytest`. Python tests need the project environment
and the compiled extension.

## Making code changes

Keep changes small and focused. Add tests for new behavior. Update docs when
user-facing behavior changes.

Follow [Conventions](CONVENTIONS.md) for API stability, upstream `oxipng`
boundaries, predictable errors, release artifacts, dependency refreshes, and
license rules.

For changes to CLI flags or behavior, update the
[command-line guide](docs/usage/command-line.md) and run
`just test tests/test_cli.py` after setup. For changes to the upstream CLI
surface, follow the [parity check](docs/process/upstream-bumps.md#checking-cli-parity-locally).

## Updating dependencies

This repo has Rust and Python lockfiles. For dependency work, run:

```bash
just upgrade-deps
just dependency-refresh-check
```

Follow [Dependency Health](docs/process/dependency-health.md) for refresh
classification, audit handling, and notice updates.

## Preparing a release

Release wheels target Python 3.10+ ABI3.

Publishing uses PyPI Trusted Publishing from GitHub Actions. Do not add PyPI
password or API-token secrets.

Before release work, read [Release Artifacts](docs/process/release-artifacts.md)
and [Rust oxipng updates](docs/process/upstream-bumps.md).

## Submitting a pull request

Before asking for review, run `just ci`. If the change touches release, wheel,
or dependency automation, also run the focused checks for that area.

For PRs, pull the branch, rebase it on current `master`, then use a rebase merge
after required checks pass. Do not squash unless the maintainer explicitly asks
for it.
