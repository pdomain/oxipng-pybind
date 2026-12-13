---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human, llm]
surfaces: [library]
---
# File Optimization and Analysis

## Agent Index

- **Kind:** feature
- **Status:** active
- **Read when:** calling or verifying `oxipng.optimize` and `oxipng.analyze` on
  PNG files on disk.

## Sub-features

- `feat.api-optimize-file` (`human, llm` / `library`) Optimize a PNG file in place or to `output`, with optional `backup=True` and `preserve_attrs=True`.
- `feat.api-analyze-file` (`human, llm` / `library`) Measure `original_size` and `optimized_size` via `analyze()` returning `OptimizationResult` without modifying files.
- `feat.api-file-errors` (`human, llm` / `library`) Map caller errors to `TypeError`/`ValueError`, filesystem errors to `FileNotFoundError`/`FileExistsError`, and bad PNGs to `PngError`.

## How to get to it

Import `optimize`, `analyze`, `OptimizationResult`, and `PngError` from
`oxipng`. Paths accept `str` or `os.PathLike[str]`.

## Driving it

- Call `optimize(input, output=...)` or omit `output` for in-place writes (`backup=True` saves `<input>.bak`).
- Call `analyze(input, ...)` for byte counts without modifying disk.
- Bad PNGs raise `PngError`, missing files raise `FileNotFoundError`, existing `.bak` raises `FileExistsError`, and file-only options on `analyze` raise `TypeError`.

```sh verify feat.api-optimize-file
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from pathlib import Path
from oxipng import RawImage, optimize

src, out = Path("cover.png"), Path("cover.opt.png")
png = RawImage(4, 4, "rgba", 8, bytes([12, 34, 56, 255] * 16)).create_optimized_png(level=0)
src.write_bytes(png)
optimize(input=src, output=out, level=2, strip="safe", preserve_attrs=True)
assert out.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
optimize(input=src, backup=True, force=True)
assert Path("cover.png.bak").read_bytes() == png
PY
```

```sh verify feat.api-analyze-file
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from pathlib import Path
from oxipng import OptimizationResult, RawImage, analyze

src = Path("check.png")
original = RawImage(4, 4, "rgb", 8, bytes([9, 8, 7] * 16)).create_optimized_png(level=0)
src.write_bytes(original)
result = analyze(input=src, level=4, strip="safe")
assert isinstance(result, OptimizationResult) and result.original_size == len(original)
assert 0 < result.optimized_size <= result.original_size and src.read_bytes() == original
PY
```

```sh verify feat.api-file-errors
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from pathlib import Path
from oxipng import PngError, RawImage, analyze, optimize

bad, good = Path("corrupt.png"), Path("exists.png")
bad.write_bytes(b"not a png")
good.write_bytes(RawImage(1, 1, "grayscale", 8, b"\x00").create_optimized_png())
Path("exists.png.bak").write_bytes(b"existing")
checks = [
    (lambda: optimize(input=bad, fix_errors=False), PngError),
    (lambda: optimize(input=Path("missing.png")), FileNotFoundError),
    (lambda: analyze(input=bad, backup=True), TypeError),
    (lambda: optimize(input=good, backup=True, force=True), FileExistsError),
]
for fn, exc in checks:
    try: fn(); raise AssertionError(exc.__name__)
    except exc: pass
PY
```

## Gotchas

- `bytes` paths raise `TypeError`; pass `str` or `os.PathLike[str]`.
- `backup=True` requires `output=None` and never overwrites an existing `.bak`.
- `analyze()` rejects `backup` and `preserve_attrs` with `TypeError`.
