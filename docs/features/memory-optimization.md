---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human, llm]
surfaces: [library]
---
# In-Memory Optimization and Safety Limits

## Agent Index

- **Kind:** feature
- **Status:** active
- **Read when:** calling or verifying `oxipng.optimize_from_memory`, option
  enums and factories, or untrusted-input limits.

## Sub-features

- `feat.api-optimize-memory` (`human, llm` / `library`) Optimize PNG bytes from `bytes`, `bytearray`, or `memoryview` and return optimized `bytes`.
- `feat.api-options-surface` (`human, llm` / `library`) Configure `level`, `strip`, `deflate`, `filter`, `interlace`, reductions, `optimize_alpha`, `scale_16`, `idat_recoding`, `fast_evaluation`, `fix_errors`, and `force`.
- `feat.api-untrusted-limits` (`human, llm` / `library`) Bound CPU time with `timeout` and reject oversized decoded images with `max_decompressed_size`.

## How to get to it

Import `optimize_from_memory`, `StripChunks`, `Deflater`, `Deflaters`,
`FilterStrategy`, `Interlacing`, and `PngError` from `oxipng`.

## Driving it

- Pass `bytes`, `bytearray`, or `memoryview` to `optimize_from_memory()`.
- Combine `StripChunks`, `Deflaters`, `FilterStrategy`, and `Interlacing` to
  control compression and chunk stripping.
- Set `timeout` and `max_decompressed_size` for untrusted PNGs; exceeding
  `max_decompressed_size` raises `PngError`.

```sh verify feat.api-optimize-memory
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from oxipng import RawImage, optimize_from_memory

png = RawImage(4, 4, "rgba", 8, bytes([10, 20, 30, 255] * 16)).create_optimized_png(level=0)
for payload in (png, bytearray(png), memoryview(png)):
    out = optimize_from_memory(data=payload, level=2)
    assert isinstance(out, bytes) and out.startswith(b"\x89PNG\r\n\x1a\n")
PY
```

```sh verify feat.api-options-surface
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from oxipng import Deflaters, FilterStrategy, Interlacing, RawImage, StripChunks, optimize_from_memory

raw = RawImage(4, 4, "rgba", 8, bytes([10, 20, 30, 0] * 16))
raw.add_png_chunk(b"tEXt", b"Comment\x00drop-me")
out = optimize_from_memory(
    data=raw.create_optimized_png(level=0), level=3, interlace=Interlacing.off,
    strip=StripChunks.strip(["tEXt"]), deflate=Deflaters.libdeflater(9),
    filter=FilterStrategy.predefined(["none", "sub"]), optimize_alpha=True,
    bit_depth_reduction=True, color_type_reduction=True, palette_reduction=True,
    grayscale_reduction=True, idat_recoding=True, fast_evaluation=True,
)
assert out.startswith(b"\x89PNG\r\n\x1a\n") and b"tEXt" not in out
PY
```

```sh verify feat.api-untrusted-limits
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from oxipng import PngError, RawImage, optimize_from_memory

png = RawImage(16, 16, "rgba", 8, bytes([1, 2, 3, 255] * 256)).create_optimized_png(level=0)
assert optimize_from_memory(data=png, timeout=2.0, max_decompressed_size=100_000).startswith(b"\x89PNG\r\n\x1a\n")
try:
    optimize_from_memory(data=png, max_decompressed_size=10)
    raise AssertionError("expected PngError")
except PngError:
    pass
PY
```

## Gotchas

- `level` rejects `bool` values with `TypeError`.
- `timeout` skips remaining trials once spent and still returns a valid PNG.
- File-only options (`backup`, `preserve_attrs`) raise `TypeError`.
