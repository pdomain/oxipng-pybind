---
kind: context
status: active
last_verified: 2026-12-12
---
# Decisions

This file records durable repository decisions and document retirement
tombstones. Append new entries rather than overwriting older ones.

## Agent Index

- **Kind:** context
- **Status:** active
- **Read when:** checking why a document was retired or reviewing durable
  repository decisions.
- **Search terms:** decisions, retirement tombstones, superseded docs,
  unfinished-work retirement.

## Retirement Tombstones

### [2026-12-12] Retired: Unfinished Work

- Old path: `docs/plans/unfinished-work.md`
- Outcome: superseded
- Superseded by: [Current State](current-state.md)
- Removal commit: recorded in git history on retirement
- Rationale kept: current release state and the GitHub settings audit caveat now
  live in [Current State](current-state.md) and
  [GitHub Settings](../process/github-settings.md). The deferred `crc32fast`
  1.5.5 update shipped in `10.2.1.post3`, and `10.2.1.post4` shipped the
  `oxipng-py` CLI. Keeping a state note under `docs/plans/` also conflicted with
  Sprawl plan linting on `docs/**/plans/*.md`.
- Remaining work: none
