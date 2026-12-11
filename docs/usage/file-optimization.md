---
kind: usage
status: active
last_verified: 2026-12-10
---
# Optimize PNG files

Use [`optimize`](../../oxipng/__init__.pyi) when the PNG is on disk.

To optimize files from a shell, use the
[command-line guide](command-line.md). This page covers the Python API.

## Write an optimized file

Write the optimized PNG to a new path:

```python
from oxipng import optimize

optimize(input="cover.png", output="cover.optimized.png", strip="safe")
```

`input` and `output` may be
[`str`](https://docs.python.org/3/library/stdtypes.html#str) or
[`os.PathLike[str]`](https://docs.python.org/3/library/os.html#os.PathLike)
values. `bytes` paths raise `TypeError`.

If `output` is omitted, `optimize` writes back to the input file.

For files from untrusted users, see
[Handle Untrusted Input](untrusted-input.md).

## Analyze without writing

Use [`analyze`](../../oxipng/__init__.pyi) to check sizes without writing a
file:

```python
from oxipng import analyze

result = analyze(input="cover.png", strip="safe")
print(result.original_size, result.optimized_size)
```

`analyze` returns an
[`OptimizationResult`](../../oxipng/__init__.pyi).
Its `original_size` and `optimized_size` values are byte counts.

## Configure optimization options

`level` must be an integer from `0` through `6`.

Most optimization options map to Rust
[`oxipng::Options`](https://docs.rs/oxipng/10.2.1/oxipng/struct.Options.html).
See [Options Surface](../architecture/options-surface.md) for the Python names
and value types.

Use `backup=True` when an in-place write should keep the original file. This
requires `output` to be omitted.

The backup path is the input path plus `.bak`. If that backup file already
exists, `optimize` raises `FileExistsError` and does not replace the existing
backup file.

```python
from oxipng import optimize

optimize(input="cover.png", backup=True, force=True)
```

Use `preserve_attrs=True` to copy the input file permissions and modification
time to the output file. This depends on operating system support.

```python
from oxipng import optimize

optimize(input="cover.png", output="out.png", preserve_attrs=True)
```

Only `optimize` accepts `backup` and `preserve_attrs`. Other APIs reject them.

You manage stdin and stdout optimization yourself. See
[Optimize PNG data in memory](memory-optimization.md#stdin-and-stdout).

## Errors optimize can raise

Caller errors raise `TypeError` or `ValueError`. File I/O errors raise normal
Python file exceptions. PNG decode and optimization errors raise `PngError`.

See [Error Mapping](../architecture/overview.md#error-mapping) for the full
mapping.

```python
from oxipng import PngError, optimize

try:
    optimize(input="possibly-corrupt.png", fix_errors=False)
except PngError:
    print("not an optimizable PNG")
```
