---
kind: process
status: active
last_verified: 2026-12-28
---
# Dependency Health

Automation and local commands check dependency health.

`cargo deny check` checks Rust dependencies.
`uv audit --locked` checks Python lockfile dependencies.

## Run Dependency Checks Locally

Run the audit gate before dependency work:

```bash
just dependency-audit
```

Run a full refresh before updating dependencies:

```bash
just dependency-refresh-check
```

Run the local daily check (dependency, upstream, and repository health checks
with JSON release-judgment output):

```bash
just daily-check
```

`just daily-check` runs `python -m scripts.daily_check`, which builds its report
with `scripts/daily_report.py`. It invokes
`python -m scripts.classify_dependency_refresh --json` for a structured
release-judgment verdict, records known unfixed advisories (such as
`pillow 13.0.0` / `GHSA-rr9w-vmjp-9cg9`) without masking unrelated audit
failures, and files `agent-ops` briefs for division `oxipng-pybind` when
action or owner review is needed.

It also checks freshness. It runs `cargo update` and `uv lock --upgrade` in a
temporary git worktree, so your checkout does not change. The
release verdict describes that refreshed tree. The check also compares the
locked `oxipng` version with the latest one on crates.io. A new version or a
`release-needed` refresh files a `decision` brief. Other lockfile updates only
appear in the report.

For third-party notice drift only, run:

```bash
just third-party-notices-check
```

For CVE (Common Vulnerabilities and Exposures) updates, prefer the smallest
lockfile change that clears the advisory.

If the vulnerable dependency is transitive, update its direct parent
dependency first.

If no fixed version exists, document these items in the PR body:

- advisory ID
- affected path
- project exploitability
- temporary mitigation

Do not ignore advisories in `.cargo/deny.toml` without both a dated comment and an
issue.

## Dependency Overrides

`[tool.uv] override-dependencies` in `pyproject.toml` forces a transitive
dependency to a version its parent does not request.

Each override needs a comment that names its advisory or reason.

Re-audit every override after each dependency upgrade.

An override can outlive its reason. Its parent may ship a fix. The forced
version may also drift far enough to break the parent.

For each override, confirm three things:

- the advisory or reason still applies
- the parent still works with the forced version
- the floor still clears the advisory

`just override-audit` automates the first check. It re-resolves the project
without overrides in an isolated virtual project. It fails when the natural
resolution already meets an override's floor. That override is removable.

The weekly refresh runs `just override-audit` as a separate step. When a
parent ships a fix, this surfaces the override for removal. The check stays out
of `just ci` to avoid blocking unrelated pull requests.

Unlike a CI failure, a failing override audit stops the prepare job before
"Run CI". No refresh PR opens that week until the override is removed.

Remove the override once the parent requests a safe version on its own.

Current overrides:

- `click>=8.3.3`: `gitlint-core[trusted-deps]` pins the vulnerable
  `click==8.1.3` (PYSEC-2026-2132, command injection in `click.edit()`).
  `click` is a dev-only transitive dependency. Commit-msg linting runs in
  pre-commit's own environment, so the override only affects the audited
  lockfile. Remove it if `gitlint` ships a release that drops the pin.
- `sh>=2.2.4`: `gitlint-core[trusted-deps]` pins the vulnerable `sh==1.14.3`
  (PYSEC-2026-3540 and GHSA-q38v-wp89-2w55, incomplete privilege drop). `sh`
  is a dev-only transitive dependency. Remove the override if `gitlint` ships
  a release that drops the pin.

## Scheduled Refresh

Automatic and scheduled triggers across `.github/workflows/` are disabled;
workflows run only on manual `workflow_dispatch`. Routine dependency,
upstream, and repository health checks run locally via `just daily-check`
(see [Local Development](local-development.md#local-daily-checks-and-systemd-timer)).

When triggered manually via `workflow_dispatch`,
`.github/workflows/dependency-health.yml` runs the remote refresh workflow:

The prepare job has read-only repository permissions. It refreshes `uv.lock`,
`Cargo.lock`, pre-commit hook revisions, and GitHub Action pins. It then
applies lint fixes, regenerates third-party notices, runs dependency audits,
runs the override audit, and runs full CI.

The "Run CI" step records its result as the `ci-passed` job output. A failure
does not abort the job.

A GitHub Action pin bump produces an unreviewed SHA. The reviewed-action-ref
security gate rejects that SHA by design, so `just ci` fails. The prepare job
still continues. It detects changes regardless of the CI outcome and lets the
publish job open a PR for human review.

A separate write-scoped publish job opens or updates a dependency refresh PR
only when the prepare job changed files. It labels the PR `ci-passed` when
local CI was green and `ci-failed` when it was red. It also adds the
`ci-passed` value to the PR body.

A `ci-failed` PR opens as a normal PR awaiting human review. It never
auto-merges. Review the new pins or other changes before merge.

After detecting changed files, the prepare job runs
`python -m scripts.classify_dependency_refresh --base-ref origin/master`. The publish
job adds the classifier label and reason to the PR.

The publish job commits only the prepare job's changed files. This keeps
lockfiles, `.pre-commit-config.yaml`, workflow action pins, generated notices,
and lint fixes in one PR.

Merge behavior depends on classification:

- `no-release-needed` PRs with a green prepare-job CI (`ci-passed`) may
  auto-merge after required checks pass.
- `release-needed` PRs open but do not auto-merge. They stay open for wrapper
  version review.
- Any `ci-failed` PR also stays open for human review and never auto-merges,
  regardless of release classification.

Branch protection remains the merge gate. Failed checks leave the PR open for
manual repair.

Find the required settings and token in
[GitHub Settings](github-settings.md).

Dependency refresh PRs use rebase auto-merge.

Third-party GitHub Actions in write-scoped workflows must be pinned to reviewed
full commit SHAs.

`scripts/update_github_actions.py` updates only the actions in the
`MANAGED_ACTIONS` list in `scripts/action_releases.py`. It sets the `dtolnay/rust-toolchain` ref to the
newest exact version ref that the action publishes. That ref must not be newer
than the latest stable Rust release.

## Local Action Pin Sign-Off

The scheduled refresh PR fails by design when a pin bump introduces an
unreviewed SHA. CI bumps the workflow YAML but not the reviewed allowlist in
`tests/helpers/workflows.py`. The mismatch makes the security gate reject the
change.

Turning that PR green is the human sign-off.

Do it locally:

```bash
just refresh-actions
```

This command bumps the workflow pins. It syncs `REVIEWED_ACTION_REFS`,
`RUST_TOOLCHAIN_VERSION`, and the `justfile` `RUST_VERSION` bootstrap pin to
match. It also prints a review report with each action's repository and
changelog link.

Review the diff and the linked release notes, then commit.

The sync mode is local only. CI still runs the script without
`--sync-reviewed-refs`, so the gate keeps its meaning.

To carry the sign-off onto the open refresh PR:

```bash
just accept-refresh-pr
```

This command rebases `automation/dependency-refresh` on `master` and syncs the
allowlist. It runs full CI, pushes the fix, and prints the `gh pr merge`
command. It stops before merging. Run the printed command yourself after
checks pass.

## Release Classification

The project classifies dependency refreshes before publication using
`scripts/classify_dependency_refresh.py`. Pass `--json` to emit a structured
JSON verdict (`release_needed`, `label`, and `reason`), which `just daily-check`
consumes alongside the existing text and `GITHUB_OUTPUT` modes.

`no-release-needed` means only tooling or non-runtime dependency state changed.

`release-needed` means the refresh may affect published artifacts.
Examples include:

- a runtime Cargo dependency change
- a Python `[project.dependencies]` change

## Third-Party Notices

`THIRD_PARTY_NOTICES.md` is generated from locked Cargo metadata. Regenerate it
after shipped Rust dependencies change:

```bash
just third-party-notices
```

Python runtime notices stay empty while `[project.dependencies]` is empty.
