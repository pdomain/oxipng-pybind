---
kind: process
status: active
last_verified: 2026-12-12
---
# Shipped Features

Choose a feature page by the capability you want to use or verify.
See the [project verification skill](../../.agents/skills/verify-app/SKILL.md)
for live launch, proof execution, and cleanup steps.

## Agent Index

- **Kind:** process
- **Status:** active
- **Read when:** looking up verified external behavior, sub-feature IDs, or
  runnable proof blocks for `oxipng-pybind`.
- **Search terms:** shipped features, feature map, verify-app, CLI features,
  Python API features, RawImage, pyoxipng compatibility.

## Coverage

Coverage is complete for all shipped external surfaces of `oxipng-pybind`:
the `oxipng-py` / `python -m oxipng` CLI, Python file optimization and analysis,
in-memory optimization with untrusted-input limits, `RawImage` encoding,
`pyoxipng` compatibility shims, and local packaging and parity verification.
Every sub-feature ID has a runnable fenced proof block verified against the
live compiled extension in isolated scratch storage.

| Feature | What you can do | Actors | Surfaces |
| --- | --- | --- | --- |
| [Command-line PNG optimization](cli-optimization.md) | Optimize files, batches, and byte streams with `oxipng-py` or `python -m oxipng`. | human, llm | cli |
| [File optimization and analysis](file-optimization.md) | Optimize PNG files on disk or measure savings with `optimize()` and `analyze()`. | human, llm | library |
| [In-memory optimization and safety limits](memory-optimization.md) | Optimize PNG bytes in memory with full options, timeouts, and decompressed-size caps. | human, llm | library |
| [Raw pixel image encoding](raw-image.md) | Encode packed raw pixel buffers, palettes, transparency, chunks, and ICC profiles to PNG. | human, llm | library |
| [pyoxipng compatibility layer](pyoxipng-compat.md) | Run legacy `pyoxipng` names and `RawImage` shapes with `DeprecationWarning` migration notices. | human, llm | library |
| [Local packaging, smoke, and parity checks](packaging-and-smoke.md) | Smoke-test the native extension, verify upstream CLI parity, and reclaim build scratch runs. | human, llm | cli |
