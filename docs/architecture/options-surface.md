---
kind: architecture
status: built
last_verified: 2026-12-10
---
# Options Surface

Most Python keyword options map to Rust
[`oxipng::Options`](https://docs.rs/oxipng/10.2.1/oxipng/struct.Options.html).

Two file-only options are not `oxipng::Options` fields. `preserve_attrs` maps
to Rust `OutFile::Path { preserve_attrs }`. The binding implements `backup`
itself.

## How Options Get Parsed and Validated

Rust starts with `oxipng::Options::from_preset(level)`. Then it applies
explicit Python overrides.

The Rust extension owns the central option parser and path conversion.
The Python facade also checks some factory arguments and rejects boolean
`level` values. DEFLATE factory values are validated during Rust option parsing.

For the shell syntax and matching Python keywords, see the
[command-line guide](../usage/command-line.md#set-optimization-options).

## Python Keyword Options

Use these options with `optimize`, `optimize_from_memory`, `analyze`, or
`RawImage.create_optimized_png`.

| Python option | Supported values |
| --- | --- |
| `level` | integers `0` through `6` |
| `interlace` | enum values or aliases: `keep`, `off`, `on`, `0`, `1` |
| `strip` | enum values, `StripChunks` factories, or aliases: `none`, `safe`, `all` |
| `deflate` | enum values, `Deflaters` factories, or aliases: `libdeflater`, `zopfli` |
| `filter` | `FilterStrategy` value or alias; non-empty list, tuple, or set |
| `fix_errors` | `bool` |
| `force` | `bool` |
| `backup` | `bool`, file API only |
| `preserve_attrs` | `bool`, file API only |
| `optimize_alpha` | `bool` or `None` |
| `bit_depth_reduction` | `bool` or `None` |
| `color_type_reduction` | `bool` or `None` |
| `palette_reduction` | `bool` or `None` |
| `grayscale_reduction` | `bool` or `None` |
| `idat_recoding` | `bool` or `None` |
| `scale_16` | `bool` or `None` |
| `fast_evaluation` | `bool` or `None` |
| `timeout` | finite, non-negative seconds or `None` |
| `max_decompressed_size` | non-negative integer bytes or `None` |

`backup` and `preserve_attrs` are valid only for `optimize`. Memory mode,
`analyze`, and `RawImage.create_optimized_png` reject them.

## Filter Values

`FilterStrategy` exposes Rust `oxipng` filter strategies as Python enum values.
It also accepts documented aliases.

`FilterStrategy.predefined(...)` maps to Rust `FilterStrategy::Predefined`. It
accepts a non-empty sequence of basic row filters:

- `none`
- `sub`
- `up`
- `average`
- `paeth`

`RowFilter` values are accepted only for old pyoxipng code. See
[Move from pyoxipng](../usage/pyoxipng-migration.md#row-filters).

## Chunk and DEFLATE Factory Functions

Use these factories for explicit chunk or DEFLATE settings:

- `StripChunks.strip(names)`
- `StripChunks.keep(names)`
- `Deflaters.libdeflater(compression)`
- `Deflaters.zopfli(iterations)`

`Deflaters.libdeflater(compression)` accepts `0` through `12`.
`Deflaters.zopfli(iterations)` accepts `1` through `255`.

## How analyze Runs Without Writing Output

[`analyze`](../../oxipng/__init__.pyi) maps to Rust `OutFile::None`. It
uses the memory-mode option parser.

For return values and examples, see
[Analyze Without Writing](../usage/file-optimization.md#analyze-without-writing).

## The Machine-Readable Surface Record

The machine-readable Rust surface record is
[oxipng-10.2.1.toml](../api-surface/oxipng-10.2.1.toml).
It records mapped upstream items and intentional gaps for the pinned version.

### oxipng 10.2.0

- `PngError::ChunkPreventsChanges`
