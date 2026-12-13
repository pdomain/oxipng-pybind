---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human, llm]
surfaces: [library]
---
# Raw Pixel Image Encoding

## Agent Index

- **Kind:** feature
- **Status:** active
- **Read when:** building optimized PNGs directly from raw pixel buffers with
  `oxipng.RawImage`.

## Sub-features

- `feat.raw-image-encode` (`human, llm` / `library`) Encode raw pixel buffers across grayscale, RGB, indexed, grayscale-alpha, and RGBA color types and bit depths `1`, `2`, `4`, `8`, and `16`.
- `feat.raw-image-metadata` (`human, llm` / `library`) Set grayscale or RGB `transparent` colors, attach safe-to-copy ancillary chunks (`add_png_chunk`), and embed ICC profiles (`add_icc_profile`).

## How to get to it

Import `RawImage`, `ColorType`, `BitDepth`, and `PngError` from `oxipng`.
Build `RawImage(width, height, color_type, bit_depth, data, ...)` and call
`create_optimized_png(...)`.

## Driving it

- Pass `ColorType` members or string names and `BitDepth` members or integers
  (`1`, `2`, `4`, `8`, `16`). Indexed images require a `palette`.
- Use `transparent` for grayscale or RGB transparency, `add_png_chunk(name, data)`
  for safe-to-copy ancillary chunks, and `add_icc_profile(bytes)` for `iCCP`.

```sh verify feat.raw-image-encode
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from oxipng import BitDepth, ColorType, PngError, RawImage

rgba = RawImage(2, 1, ColorType.rgba, BitDepth.eight, bytes([255, 0, 0, 255, 0, 0, 255, 128])).create_optimized_png(level=2)
indexed = RawImage(2, 1, "indexed", 8, bytes([0, 1]), palette=[(255, 0, 0), (0, 0, 255, 128)]).create_optimized_png()
assert rgba.startswith(b"\x89PNG\r\n\x1a\n") and indexed.startswith(b"\x89PNG\r\n\x1a\n")
try:
    RawImage(1, 1, ColorType.rgb, BitDepth.eight, b"\xff")
    raise AssertionError("expected PngError")
except PngError:
    pass
PY
```

```sh verify feat.raw-image-metadata
"$REPO_ROOT/.venv/bin/python" - <<'PY'
from oxipng import BitDepth, ColorType, RawImage

raw = RawImage(1, 1, ColorType.rgb, BitDepth.eight, bytes([255, 0, 0]), transparent=(255, 0, 0))
raw.add_png_chunk(b"tEXt", b"Comment\x00raw-proof")
raw.add_icc_profile(b"sample-icc-profile")
png = raw.create_optimized_png()
assert png.startswith(b"\x89PNG\r\n\x1a\n") and b"tEXt" in png and b"iCCP" in png
PY
```

## Gotchas

- `add_png_chunk()` rejects structural chunks (`IHDR`, `PLTE`, `IDAT`, `IEND`,
  `tRNS`, `iCCP`) and non-`bytes` chunk names.
- `transparent` is valid only for `grayscale` and `rgb`; indexed images store
  alpha in `palette` tuples.
- `create_optimized_png()` rejects file-only options (`backup`, `preserve_attrs`).
