---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human, llm]
surfaces: [cli]
---
# Command-Line PNG Optimization

## Agent Index

- **Kind:** feature
- **Status:** active
- **Read when:** running or verifying `oxipng-py` or `python -m oxipng` on
  files, directories, or stdin/stdout streams.

## Sub-features

- `feat.cli-single-and-batch` (`human, llm` / `cli`) Optimize single files in place, to `--out`, into `--dir`, recursively with `-r`, and with `--backup` or `-p`.
- `feat.cli-stream-and-dry-run` (`human, llm` / `cli`) Optimize stdin (`-`) to stdout, stream one file with `--stdout`, preview sizes with `--dry-run`, and emit `--json`.
- `feat.cli-options-and-exit-codes` (`human, llm` / `cli`) Apply optimization flags and limits, print `--help` or `--version`, and return exit codes `0`, `1`, `2`, and `3`.

## How to get to it

Run `oxipng-py [OPTIONS] <FILE>...` or `python -m oxipng [OPTIONS] <FILE>...`
from any shell where `oxipng-pybind` is installed. Both entry points accept
the same flags and return the same exit codes.

## Driving it

- Single and batch files write in place by default, or to `--out` for one
  input or `--dir` for many inputs. Pass `-r` to walk directories and `--backup`
  to save `<file>.bak` before overwriting.
- Pass `-` to read one PNG from stdin and write PNG bytes to stdout. Pass
  `--dry-run --json` for a single JSON object with `results` entries containing
  `input`, `status`, `output`, `insize`, and `outsize`.
- Exit code `0` means success, `1` means at least one target failed, `2` means
  invalid arguments, and `3` means no matching PNG files were found.

```sh verify feat.cli-single-and-batch
PY="$REPO_ROOT/.venv/bin/python"
CLI="$REPO_ROOT/.venv/bin/oxipng-py"
"$PY" -c 'import oxipng, pathlib; raw = oxipng.RawImage(2, 2, "rgba", 8, bytes([255,0,0,255]*4)); pathlib.Path("sample.png").write_bytes(raw.create_optimized_png(level=0))'
mkdir -p batch/sub outdir
cp sample.png batch/sub/a.png
"$CLI" --backup -o 2 --strip safe sample.png
test -f sample.png.bak
"$CLI" --out single.png sample.png
test -s single.png
"$CLI" -r --dir outdir batch
test -s outdir/a.png
```

```sh verify feat.cli-stream-and-dry-run
PY="$REPO_ROOT/.venv/bin/python"
CLI="$REPO_ROOT/.venv/bin/oxipng-py"
"$PY" -c 'import oxipng, pathlib; raw = oxipng.RawImage(2, 2, "rgba", 8, bytes([0,255,0,255]*4)); pathlib.Path("in.png").write_bytes(raw.create_optimized_png(level=0))'
"$CLI" - < in.png > from-stdin.png
"$PY" -c 'import pathlib; assert pathlib.Path("from-stdin.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")'
"$CLI" --stdout in.png > from-stdout.png
"$PY" -c 'import pathlib; assert pathlib.Path("from-stdout.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")'
"$PY" -m oxipng --dry-run --json in.png > report.json
"$PY" -c 'import json; d = json.load(open("report.json")); r = d["results"][0]; assert r["status"] == "success" and r["output"] is None and r["insize"] > 0 and r["outsize"] > 0'
```

```sh verify feat.cli-options-and-exit-codes
PY="$REPO_ROOT/.venv/bin/python"
CLI="$REPO_ROOT/.venv/bin/oxipng-py"
"$CLI" --version | grep -Fq "oxipng-py"
"$CLI" --help | grep -Fq -- "--max-raw-size"
mkdir empty_dir
code=0; "$CLI" -r empty_dir >/dev/null 2>&1 || code=$?; test "$code" -eq 3
printf 'not a png' > bad.png
code=0; "$CLI" bad.png >/dev/null 2>&1 || code=$?; test "$code" -eq 1
code=0; "$CLI" --quiet --verbose bad.png >/dev/null 2>&1 || code=$?; test "$code" -eq 2
```

## Gotchas

- Put options before input file paths. Passing `--out` or `--stdout` with more
  than one input exits `2`.
- `--backup` fails if `<file>.bak` already exists and is rejected with `--out`,
  `--dir`, `--stdout`, or stdin.
- `--json` cannot be combined with PNG byte output to stdout.
