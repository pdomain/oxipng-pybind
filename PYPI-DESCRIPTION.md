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

The package installs `oxipng-py` and also runs via `python -m oxipng`.
Pass input paths directly. The command optimizes files in place by default.
Run `oxipng-py --help` for the available options.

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

See the [command-line guide](https://github.com/pdomain/oxipng-pybind/blob/master/docs/usage/command-line.md)
for flags, examples, differences from native oxipng, and Python equivalents.

## Links

- [Project home](https://github.com/pdomain/oxipng-pybind)
- [Upstream `oxipng` (Rust)](https://github.com/oxipng/oxipng)
- [Contribution guide](https://github.com/pdomain/oxipng-pybind/blob/master/CONTRIBUTING.md)
- [Untrusted input guidance](https://github.com/pdomain/oxipng-pybind/blob/master/docs/usage/untrusted-input.md)
