---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human, llm]
surfaces: [library]
---
# pyoxipng Compatibility Layer

## Agent Index

- **Kind:** feature
- **Status:** active
- **Read when:** running or migrating legacy `pyoxipng` API calls on
  `oxipng-pybind`.

## Sub-features

- `feat.compat-deprecated-aliases` (`human, llm` / `library`) Support legacy `RowFilter`, `Interlacing.Off`, `Interlacing.Adam7`, callable `StripChunks`, and callable `ColorType` factories with `DeprecationWarning`.
- `feat.compat-raw-image-order` (`human, llm` / `library`) Support legacy `RawImage(data, width, height, color_type=ColorType.rgba())` argument order with `DeprecationWarning` while rejecting mixed legacy and stable shapes.

## How to get to it

Import the legacy names directly from `oxipng` (`RowFilter`, `Interlacing`,
`StripChunks`, `ColorType`, `RawImage`). Compatibility behavior tracks
`pyoxipng` 9.1.1 and warns so callers can migrate to the stable API.

## Driving it

- Access `RowFilter.*`, `Interlacing.Off`, `Interlacing.Adam7`, or call
  `StripChunks.safe()` and `ColorType.rgba()` under `warnings.catch_warnings()`
  to verify both working optimization and `DeprecationWarning`.
- Call `RawImage(data, width, height, color_type=ColorType.rgba())` for legacy
  order, and confirm mixing legacy order with uncalled `ColorType.rgba` raises
  `TypeError`.

```sh verify feat.compat-deprecated-aliases
"$REPO_ROOT/.venv/bin/python" - <<'PY'
import warnings
from oxipng import ColorType, Interlacing, RawImage, RowFilter, StripChunks, optimize_from_memory

png = RawImage(2, 2, ColorType.rgba, 8, bytes([1, 2, 3, 255] * 4)).create_optimized_png(level=0)

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    out = optimize_from_memory(
        data=png,
        interlace=Interlacing.Off,
        strip=StripChunks.safe(),
        filter=[RowFilter.NoOp, RowFilter.Sub],
    )

assert out.startswith(b"\x89PNG\r\n\x1a\n")
assert any(issubclass(w.category, DeprecationWarning) for w in caught)
PY
```

```sh verify feat.compat-raw-image-order
"$REPO_ROOT/.venv/bin/python" - <<'PY'
import warnings
from oxipng import ColorType, RawImage

pixels = bytes([255, 0, 0, 255])
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    raw = RawImage(pixels, 1, 1, color_type=ColorType.rgba())
    png = raw.create_optimized_png()

assert png.startswith(b"\x89PNG\r\n\x1a\n")
assert any(issubclass(w.category, DeprecationWarning) for w in caught)

with warnings.catch_warnings(record=True):
    warnings.simplefilter("always")
    try:
        RawImage(pixels, 1, 1, color_type=ColorType.rgba)
        raise AssertionError("expected TypeError for mixed legacy/stable RawImage shape")
    except TypeError:
        pass
PY
```

## Gotchas

- `StripChunks.strip(...)`, `StripChunks.keep(...)`, `Deflaters.libdeflater(...)`,
  and `Deflaters.zopfli(...)` are stable API and do not emit
  `DeprecationWarning`.
- Do not mix legacy `RawImage(data, width, height, ...)` order with stable
  enum values like `ColorType.rgba`; the legacy order requires a called
  descriptor such as `ColorType.rgba()`.
