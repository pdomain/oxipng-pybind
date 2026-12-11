---
kind: usage
status: active
last_verified: 2026-12-10
---
# Handle Untrusted Input

Set a timeout and a decompressed-size limit whenever you optimize PNG data
from an untrusted source, such as a user upload, a queue, or another
attacker-controlled input.

PNG optimization can use a lot of CPU and memory. An untrusted file can force
the optimizer to run long or allocate large buffers.

## Set a timeout and a size limit

Set both a timeout and a decompressed-size limit:

```python
from oxipng import optimize_from_memory

optimized = optimize_from_memory(
    data=data,
    timeout=2.0,
    max_decompressed_size=50_000_000,
)
```

`timeout` limits optimizer work. Once the time is spent, the optimizer skips
further trials and still returns a valid PNG, so a call can run slightly past
the limit.

`max_decompressed_size` rejects PNGs whose decompressed IDAT data exceeds the
configured byte count. It defaults to `None`.

Set a separate upload or read limit before loading bytes. The memory API
receives bytes after Python has already read them.

## Apply the same limits to file uploads

Use the same limits for files:

```python
from oxipng import optimize

optimize(input="upload.png", timeout=2.0, max_decompressed_size=50_000_000)
```

## Use conservative settings under latency pressure

Use conservative compression settings during web requests or other
latency-sensitive work.

Turn on `fix_errors` or `force` only when the caller accepts the extra work
these options add.

## Set CLI limits

```bash
oxipng-py --timeout 2 --max-raw-size 50MB upload.png
```

These flags limit optimizer work and decompressed image size. For untrusted
streams, enforce a separate input byte limit before handing data to the CLI.
See the [command-line guide](command-line.md#set-optimization-options).

## Enforce limits on stdin and stdout

For stdin and stdout, use the memory API and enforce a read limit before
optimization:

```python
import sys

from oxipng import optimize_from_memory

limit = 50_000_000
data = sys.stdin.buffer.read(limit + 1)
if len(data) > limit:
    raise ValueError("input is too large")

optimized = optimize_from_memory(
    data=data,
    timeout=2.0,
    max_decompressed_size=limit,
)
sys.stdout.buffer.write(optimized)
```

See [Optimize PNG data in memory](memory-optimization.md#stdin-and-stdout) for
the basic stream pattern.

See [Options Surface](../architecture/options-surface.md) for supported
option names and value types.
