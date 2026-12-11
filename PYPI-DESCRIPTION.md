# oxipng-pybind

`oxipng-pybind` is a Python wrapper for [`oxipng`](https://github.com/oxipng/oxipng). It optimizes PNG files and
raw bytes.

Install it with:

```bash
python -m pip install oxipng-pybind
```

If no wheel is available for your platform, see
[`Build from source`](https://github.com/pdomain/oxipng-pybind/blob/master/docs/usage/build-from-source.md).

## Main API

- [`optimize`](https://github.com/pdomain/oxipng-pybind/blob/master/docs/usage/file-optimization.md)
  reads and writes PNG files.
- [`optimize_from_memory`](https://github.com/pdomain/oxipng-pybind/blob/master/docs/usage/memory-optimization.md)
  reads and writes PNG bytes.
- [`RawImage`](https://github.com/pdomain/oxipng-pybind/blob/master/docs/usage/raw-image.md)
  builds PNG bytes from packed pixel data.
- `analyze` reports size and option details.

Error handling:

- Image decode and optimization failures raise `PngError`.
- Caller mistakes raise normal Python exceptions.

This project can replace `pyoxipng` for most use cases.

It tracks upstream Rust `oxipng` version updates.

## Command Line

The package installs the `oxipng-py` command and also runs via
`python -m oxipng`. It tracks upstream Rust `oxipng` 10.2.1 flags as far as
the Python bindings support, including stdin/stdout (`-`, `--stdout`),
`-r`/`--recursive`, `--dir`, `--out`, `-d`/`--dry-run`, `-q`/`--quiet`,
`-v`/`--verbose`, `-j`/`--json`, `-s`/`--strip`, `--keep`, `-i`/`--interlace`,
`-f`/`--filters`, `--zc`, `-z`/`-Z`/`--zopfli`, `--zi`, `--nb`/`--nc`/`--np`/
`--ng`/`--nx`/`--nz`, `--scale16`, `--timeout`, `--max-raw-size`, and
`--backup`. Run `oxipng-py --help` to see all options.

With [uv](https://docs.astral.sh/uv/), you can run it without a manual install:

```bash
uvx --from oxipng-pybind oxipng-py -o max --strip safe image.png
```

Or install it as a tool:

```bash
uv tool install oxipng-pybind
```

Or run it with Python after installing the package:

```bash
python -m oxipng -o max --strip safe image.png
```

The command is named `oxipng-py` so it does not shadow a native Rust `oxipng`
binary on `PATH`. If you want the shorter name in your shell, add an alias:

```bash
alias oxipng=oxipng-py
```

Flags not exposed by the Python bindings (`-t`/`--threads`, `--brute-level`,
`--brute-lines`, and `--ziwi`) are omitted. Multi-file runs process files
sequentially and exit `1` if any file fails.

## Links

- [Project home](https://github.com/pdomain/oxipng-pybind)
- [Upstream `oxipng` (Rust)](https://github.com/oxipng/oxipng)
- [Contribution guide](https://github.com/pdomain/oxipng-pybind/blob/master/CONTRIBUTING.md)
- [Untrusted input guidance](https://github.com/pdomain/oxipng-pybind/blob/master/docs/usage/untrusted-input.md)
