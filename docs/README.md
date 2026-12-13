---
kind: process
status: active
last_verified: 2026-12-10
---
# Documentation Map

This map shows where to find each project doc.

## Agent Index

- **Kind:** process
- **Status:** active
- **Read when:** locating a project doc by topic — usage, architecture, process,
  plans, issues, or API surface.
- **Search terms:** documentation map, docs index, folder guide, where are the
  docs.

| Folder | Purpose | Use when |
| --- | --- | --- |
| `architecture/` | Durable reference for how the system works today. | You need current contracts or diagrams. |
| `api-surface/` | Package-specific upstream API manifests. | You need tracked Rust `oxipng` API snapshots. |
| `context/` | Current project state and retirement decisions. | You need active release status or decision records. |
| `features/` | Verified external feature docs with runnable proofs. | You need operator behavior or verification steps. |
| `issues/` | Governed, evidence-bearing issue reports. | You file or look up a bug, regression, or investigation. |
| `plans/` | Active implementation plans. | You are tracking an active plan with a budget table. |
| `process/` | Workflow conventions and release process. | You need team workflow rules. |
| `usage/` | Downstream reference. | You need to use or integrate the package. |

This repo keeps only current docs folders. Use Git history for old plans,
specs, and reports.

## Agent context

- [Agent guidance (AGENTS.md)](../AGENTS.md)
- [Agent Practice Docs rules (AGENT-PRACTICE-DOCS.md)](../AGENT-PRACTICE-DOCS.md)

## Usage

- [Optimize PNGs with oxipng-py](usage/command-line.md)
- [Optimize PNG files](usage/file-optimization.md)
- [Optimize PNG data in memory](usage/memory-optimization.md)
- [Create PNGs from raw pixels](usage/raw-image.md)
- [Handle untrusted input](usage/untrusted-input.md)
- [Build from source](usage/build-from-source.md)
- [Move from pyoxipng](usage/pyoxipng-migration.md)

## Architecture

- [Architecture overview](architecture/overview.md)
- [API compatibility](architecture/api-compatibility.md)
- [Options surface](architecture/options-surface.md)
- [Test architecture](architecture/test-architecture.md)
- [Upstream API surface scan](api-surface/oxipng-10.2.1.toml)

## Process

- [Dependency health](process/dependency-health.md)
- [GitHub settings](process/github-settings.md)
- [Local development](process/local-development.md)
- [Manual release](process/manual-release.md)
- [Release artifacts](process/release-artifacts.md)
- [Rust oxipng updates](process/upstream-bumps.md)
- [Writing style](process/writing-style.md)
- [Lint deviations](process/lint-deviations.md)

## Issues

- [Issue reports and template](issues/README.md)

## Features

- [Shipped features index](features/README.md)

## Project state

- [Current state](context/current-state.md)
- [Decisions](context/decisions.md)
