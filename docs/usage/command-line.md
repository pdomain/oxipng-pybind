---
kind: usage
status: active
last_verified: 2026-12-10
---
# Optimize PNGs with oxipng-py

Use `oxipng-py` to optimize PNG files, batches, or a PNG byte stream.
The `oxipng-pybind` package also provides the same command through
`python -m oxipng`.

## Run the command

```text
oxipng-py [OPTIONS] <FILE>...
```

Put any options first, followed by one or more input paths. Both entry points
use the same arguments and have no subcommands.

```bash
oxipng-py --backup -o max --strip safe image.png
oxipng-py -o max --strip safe first.png second.png
oxipng-py -r --dir optimized images/
oxipng-py --dry-run --json image.png
oxipng-py - < image.png > optimized.png
```

The default is to optimize files in place. A directory requires `-r`.
Recursive discovery includes `.png` and `.apng` files without regard to
extension case. On Windows the CLI expands wildcard input paths. On other
platforms the shell handles expansion.

Pass `-` as the only input path to read one PNG from stdin. It writes PNG bytes to stdout unless you pass `--out` or request a dry run.
Use `--stdout` to send a file's optimized PNG bytes to a pipe.

## Choose input and output

| CLI argument | CLI behavior | How to do this with the Python API |
| --- | --- | --- |
| `FILE ...` | Optimize one or more input files. Use a single `-` for stdin. | Call `optimize` per file or pass bytes to `optimize_from_memory`. |
| `-r`, `--recursive` | Walk input directories. | Discover paths with `pathlib.Path` and call `optimize` per file. |
| `--out FILE` | Write one input to the specified destination. | `optimize(input, output=...)` or write the returned bytes. |
| `--dir DIRECTORY` | Create an output directory as needed and write each result using its input basename. Subdirectories with the same basename can collide. | Choose an output path per file. |
| `--stdout` | Write one optimized PNG to stdout. | Write the result of `optimize_from_memory` to `sys.stdout.buffer`. |
| `-d`, `--dry-run` | Report sizes without saving a PNG. A supplied `--dir` can still create a directory. | `analyze(path, ...)` for a file. For stdin, optimize in memory and compare byte lengths. |
| `-p`, `--preserve` | Preserve file attributes when writing file output from a file input. | `optimize(..., preserve_attrs=True)` |
| `--backup` | Copy the original to `image.png.bak` before in-place optimization. An existing backup causes an error. | `optimize(..., backup=True)` |

Choose at most one of `--out`, `--dir`, and `--stdout`. Both `--out` and
`--stdout` take one input file, including after recursive expansion.
Stdin accepts `--out` but disallows `--dir`. Use `--backup` only for
in-place file writes.

## Set optimization options

Use the CLI options in shell commands. Use the Python keyword arguments in
calls to `optimize`, `analyze`, or `optimize_from_memory`. Import the enum and
factory names from `oxipng`. See [Call the Python API directly](#call-the-python-api-directly)
for a complete example.

| CLI option | CLI behavior | Python API keyword argument |
| --- | --- | --- |
| `-o LEVEL`, `--opt LEVEL` | Choose preset `0` through `6`. `max` means `6`. Default is `2`. | `level=N` |
| `-s` | Strip metadata that does not affect display. | `strip=StripChunks.safe` |
| `--strip MODE` | Use `none`, `safe`, `all`, or a comma-separated chunk list. | `strip=StripChunks.none`, `StripChunks.safe`, `StripChunks.all`, or `StripChunks.strip(names)` |
| `--keep LIST` | Strip metadata except for the named chunks. The list can include `display`. | `strip=StripChunks.keep(names)` with the display names expanded. |
| `-i MODE`, `--interlace MODE` | Use `off` or `0`, `on` or `1`, or `keep`. The CLI defaults to `off`, or `keep` with `--nx`. | `interlace=Interlacing.off`, `Interlacing.on`, or `Interlacing.keep` |
| `-a`, `--alpha` | Optimize fully transparent pixels. | `optimize_alpha=True` |
| `--scale16` | Scale 16-bit channels down to 8 bits, which can lose precision. | `scale_16=True` |
| `-f LIST`, `--filters LIST` | Try one filter ID from `0` through `9`, an inclusive range such as `0-4`, or a list such as `0,5,9`. | `filter=("0", "5", "9")` for that list. |
| `--fast` | Use fast filter evaluation. | `fast_evaluation=True` |
| `--nb` | Keep bit depth. | `bit_depth_reduction=False` |
| `--nc` | Keep color type. | `color_type_reduction=False` |
| `--np` | Keep palette. | `palette_reduction=False` |
| `--ng` | Keep grayscale mode. | `grayscale_reduction=False` |
| `--nx` | Apply all four reduction switches above. | Set all four reduction keywords to `False`. Also set `interlace=Interlacing.keep` to match the CLI default with this flag. |
| `--nz` | Skip IDAT recompression unless needed. | `idat_recoding=False` |
| `--zc LEVEL` | Set the libdeflater compression level from `0` through `12`. | `deflate=Deflaters.libdeflater(level)` |
| `-z`, `-Z`, `--zopfli` | Use slower Zopfli compression. Mutually exclusive with `--zc`. | `deflate=Deflater.zopfli` |
| `--zi ITERATIONS` | Set Zopfli iterations from `1` through `255`. Requires Zopfli. | `deflate=Deflaters.zopfli(iterations)` |
| `--fix` | Try to repair PNG decode errors. | `fix_errors=True` |
| `--force` | Write output even if it grows. | `force=True` |
| `--timeout SECONDS` | Limit optimizer work per image. Accepts fractional seconds. | `timeout=seconds` |
| `--max-raw-size BYTES` | Reject images whose decompressed IDAT data exceeds the limit. Use bytes or suffixes such as `50MB` or `50MiB`. | `max_decompressed_size=byte_count` |

Choose at most one of `-s`, `--strip`, and `--keep`. Each `--strip` preset
stands alone. Chunk names are case-sensitive and have four ASCII letters.
The CLI handles `IHDR`, `IDAT`, `tRNS`, `PLTE`, and `IEND` internally.
With `--keep display`, the CLI adds `cICP`, `iCCP`, `sRGB`, `pHYs`,
`acTL`, `fcTL`, and `fdAT` to the keep list.

See the [filter IDs and named Python values](../architecture/options-surface.md#filter-values)
and [how the input limits work](untrusted-input.md).

## Read results and exit codes

| Option | Behavior |
| --- | --- |
| `-h`, `--help` | Print the command syntax and options. |
| `-V`, `--version` | Print the installed package version. |
| `-v`, `--verbose` | Include per-file sizes in the text summary. |
| `-q`, `--quiet` | Hide the text summary. Errors still go to stderr. |
| `-j`, `--json` | Write one JSON object to stdout. |
| `--sequential` | Accept the upstream flag. The CLI already processes input files one at a time. |

`--quiet` and `--verbose` are mutually exclusive. JSON replaces the text
summary. Each successful entry in the JSON `results` array contains
`input`, `status: success`, `output`, `insize`, and `outsize`. Sizes are
in bytes. A dry run sets `output` to `null`. Each failed entry contains
`input`, `status: error`, and `error`. When stdout carries PNG bytes, the
CLI omits the text summary and rejects `--json`.

The CLI continues with later files after an individual file fails.

| Exit code | Meaning |
| --- | --- |
| `0` | All inputs succeeded, or help or version printed. |
| `1` | At least one input failed, or the output directory could not be prepared. |
| `2` | Invalid command-line arguments. |
| `3` | No files were found. |

## Move from native oxipng

The CLI tracks the options in the pinned Rust `oxipng` 10.2.1 release.
The Python binding leaves out `-t`/`--threads`, `--brute-level`,
`--brute-lines`, and `--ziwi`. It exposes neither a thread pool setting nor
custom brute-filter parameters or Zopfli's iterations-without-improvement
setting. Use `-d` or `--dry-run` to preview the result. Neither CLI offers
`-c` or `--check`.

The Python CLI adds `--backup` for in-place copies and `--strip none` to
select no explicit stripping. Omitting metadata flags selects the same
stripping mode as `--strip none`.
See the [tracked CLI flag manifest](../api-surface/oxipng-10.2.1.toml).

## Call the Python API directly

Call the Python functions for scripts that need Python results or exceptions.
Pass `interlace=Interlacing.off` to match the CLI's normal default and set
`level=6` to match `-o max`.

```python
from oxipng import Interlacing, StripChunks, analyze, optimize

options = dict(level=6, interlace=Interlacing.off, strip=StripChunks.safe)
result = analyze("image.png", **options)
print(result.original_size, result.optimized_size)
optimize("image.png", backup=True, **options)
```

For a byte stream, see the [stdin and stdout example](memory-optimization.md#stdin-and-stdout).
For a batch, take care of discovery, output paths, and reporting in your
calling code. To run the CLI itself from Python, use
`subprocess.run([sys.executable, "-m", "oxipng", "--dry-run", "image.png"], check=True)`.

## Agent Index

- **Kind:** usage
- **Status:** active
- **Read when:** using the CLI, moving from native oxipng, or mapping flags to Python.
- **Search terms:** oxipng-py, CLI flags, command line, aliases, backup, stdin,
  stdout, dry run, JSON, upstream parity, Python API keyword arguments.
