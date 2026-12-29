---
kind: process
status: active
last_verified: 2026-12-10
---
# Upstream Bumps

`oxipng-pybind` tracks upstream `oxipng` releases.

## How the Bump Workflow Runs

The scheduled
[`upstream-bump`](../../.github/workflows/upstream-bump.yml) workflow runs
weekly and on demand.

The prepare job uses read-only repository permissions. It:

1. Reads the latest release from upstream `oxipng`.
2. Updates `Cargo.toml`, `Cargo.lock`, `pyproject.toml`, and `uv.lock`, and
   prepends an upstream release note in `CHANGELOG.md` under `Release Notes`.
3. Regenerates third-party notices.
4. Fetches the matching upstream source tag.
5. Copies the prior API surface manifest when the target version needs one.
6. Runs `python -m scripts.scan_upstream_surface --update-docs`. This scans the Rust
   library surface and validates upstream `src/cli.rs` flags, aliases, and values
   against the `[cli.*]` tables in `docs/api-surface/oxipng-<version>.toml`.
7. Runs the full CI gate before any pull request is published.

The publish job has write permissions. It opens or updates the bump pull
request only when files changed. The pull request body includes the upstream
surface scan summary.

The job also opens or updates one `upstream-surface` triage issue per
upstream version.

The workflow never pushes directly to `master`.

## Checking CLI Parity Locally

After `just setup`, run `just check-cli-parity` to compare the pinned upstream
crate's `src/cli.rs` in the local Cargo registry with the `[cli.*]` tables in the
active API surface manifest.

```bash
just check-cli-parity
```

Both `just check` and `just ci` run this recipe.

The manifest records binding-omitted flags (`-t`/`--threads`, `--brute-level`,
`--brute-lines`, `--ziwi`) in `[cli.omitted]`, Python-only extensions
(`--backup` and `--strip none`) in `[cli.extensions]` and
`[cli.value_extensions]`, and intentional absences (`-c`/`--check`) in
`[cli.absent]`. The `tests/test_cli.py` suite also validates the live
`oxipng-py` parser and display chunk list against the same upstream crate.

## Release Tags

[`release-tag`](../../.github/workflows/release-tag.yml) creates tags for
eligible automated upstream bump commits after they land on `master`.

It continues only when the latest `master` commit is the automated upstream bump
commit and `project.version` changed from the parent commit. For
`workflow_run` events, it also confirms that `master` still matches the completed
run.

Before tagging, the workflow runs these checks, in order:

1. The strict release tag check passes.
2. No matching Git tag exists.
3. `ci.yml` passes on the same commit.
4. `api-matrix.yml` passes on the same commit.
5. The version is absent from PyPI.

Automated tags use `v<project.version>`, such as `v10.1.1` or
`v10.1.1.post1`. See [Release Artifacts](release-artifacts.md) for tag-driven
wheel publishing.

`RELEASE_TAG_TOKEN` must be a repository secret backed by a PAT or GitHub App
token that can push tags and trigger downstream workflows. Do not use the
default `GITHUB_TOKEN` for release tags, because those tag pushes do not start
the normal wheel publishing workflow.

## How Versions Are Bumped

The Python package version is the public wrapper release version.

The Cargo package version stays SemVer-compatible. It does not need to match a
Python `.postN` release.

The `Cargo.toml` `oxi` dependency pin records the upstream `oxipng` version.

The API surface manifest records the same upstream version as the `oxi` pin.

For wrapper-only fixes, run the wrapper post bump:

```bash
uv run --group dev python -m scripts.bump_upstream --wrapper-post
```

This changes `pyproject.toml` from `10.1.1` to `10.1.1.post1`, or from
`10.1.1.post1` to `10.1.1.post2`. It also refreshes `uv.lock`.

For upstream releases, run the default bump:

```bash
uv run --group dev python -m scripts.bump_upstream
```

To pin a reviewed upstream release instead of reading the latest GitHub
release, pass its exact version:

```bash
uv run --group dev python -m scripts.bump_upstream --version 10.2.0
```

`--version` and `--wrapper-post` are mutually exclusive. Argument validation
finishes before either command edits release files.

The script checks crates.io for the target `oxipng` crate before editing
files.

If crates.io has not yet indexed the matching crate, the scheduled run exits
successfully without changing any files. It prints a message noting that the
run is retryable. The next scheduled or manual run can then pick up the same
upstream version.

If the pinned upstream version is already current, the script leaves existing
wrapper post releases unchanged.

When upstream moves from `10.1.1` to `10.2.0`, the script resets the Python
and Cargo package versions to `10.2.0` and pins `oxi` to `=10.2.0`.

Third-party GitHub Actions in write-scoped jobs must be pinned to reviewed full
commit SHAs. Review updated SHAs before merging workflow maintenance changes.

## Required Repository Settings

Use the required repository settings in [GitHub Settings](github-settings.md).

The `UPSTREAM_BUMP_TOKEN` token must be able to push branches, create pull
requests, and create issues and labels. Bump PRs then trigger normal PR CI
checks, and the publish job can update the `upstream-surface` issue.

## How Bump Pull Requests Merge

Upstream bump pull requests auto-merge, using a rebase merge, only after CI
and wheel checks pass. The workflow waits for wheel checks before enabling auto-merge.
The scan must also report no broken exposed mappings.

The automation command is:

```bash
gh pr merge --auto --rebase --delete-branch
```

If upstream `oxipng` changes break the wrapper, CI fails and the bump pull
request remains open for manual repair.

For manual repair, pull the PR branch, rebase it on current `master`, then merge
with the rebase merge method.
