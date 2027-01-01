"""Command-line entry point tests."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from importlib import metadata
from io import BytesIO
from pathlib import Path
from typing import Any, cast

import pytest

import oxipng
from oxipng._cli.arguments import build_parser
from oxipng._cli.chunks import DISPLAY_CHUNKS, STRIP_PRESETS
from oxipng._cli.values import INTERLACE_VALUES, LEVEL_VALUES, MAX_ZC_LEVEL
from oxipng.cli import CliOptions, format_bytes, main, parse_options
from scripts.scan_upstream_surface import (
    current_manifest_path,
    find_upstream_crate_dir,
    load_manifest,
)
from scripts.upstream.cli_source import parse_upstream_cli
from scripts.upstream.local_cli_check import LocalCliSurface, validate_local_cli
from tests.helpers.cli_perf import measure_cli_batch_optimize
from tests.helpers.png import assert_png_path, assert_png_structure, make_png_bytes, png_chunk_names


class _ByteStream:
    buffer: BytesIO

    def __init__(self, data: bytes = b"") -> None:
        self.buffer = BytesIO(data)


def _ihdr_interlace_method(data: bytes) -> int:
    # PNG signature (8) + IHDR length (4) + "IHDR" (4) + 12 bytes of IHDR before interlace byte.
    return data[28]


def _make_interlaced_png(tmp_path: Path, name: str = "interlaced.png") -> Path:
    path = tmp_path / name
    path.write_bytes(make_png_bytes())
    oxipng.optimize(path, interlace=oxipng.Interlacing.on, force=True)
    assert _ihdr_interlace_method(path.read_bytes()) == 1
    return path


def test_cli_optimizes_files_in_place(png_path: Path) -> None:
    assert main(["-o", "max", "--strip", "all", str(png_path)]) == 0

    assert_png_path(png_path)
    assert b"tEXt" not in png_chunk_names(png_path.read_bytes())


def test_cli_writes_out_without_modifying_input(png_path: Path, tmp_path: Path) -> None:
    original = png_path.read_bytes()
    output = tmp_path / "out.png"

    assert main(["-Z", "-i", "0", "--out", str(output), str(png_path)]) == 0

    assert_png_path(output)
    assert png_path.read_bytes() == original


@pytest.mark.parametrize("flag", ["-z", "-Z", "--zopfli"])
def test_cli_zopfli_aliases_and_iterations(flag: str, png_path: Path, tmp_path: Path) -> None:
    output = tmp_path / "zopfli.png"
    options = parse_options([flag, "--zi", "3", "--out", str(output), str(png_path)])

    assert options.zopfli is True
    assert options.zopfli_iterations == 3
    assert main([flag, "--zi", "3", "--out", str(output), str(png_path)]) == 0
    assert_png_path(output)


@pytest.mark.parametrize("flag", ["-V", "--version"])
def test_cli_version_flag_prints_prog_and_version(
    flag: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main([flag])

    assert exc_info.value.code == 0
    expected_version = metadata.version("oxipng-pybind")
    assert capsys.readouterr().out.strip() == f"oxipng-py {expected_version}"


def test_cli_version_falls_back_when_distribution_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def missing_version(_name: str) -> str:
        raise metadata.PackageNotFoundError("oxipng-pybind")

    monkeypatch.setattr(metadata, "version", missing_version)

    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])

    assert exc_info.value.code == 0
    assert capsys.readouterr().out.strip() == "oxipng-py unknown"


def test_cli_interlace_keep_preserves_interlaced_png(tmp_path: Path) -> None:
    interlaced = _make_interlaced_png(tmp_path)

    assert main(["-i", "keep", "--force", str(interlaced)]) == 0

    assert_png_path(interlaced)
    assert _ihdr_interlace_method(interlaced.read_bytes()) == 1


def test_cli_default_interlace_matches_upstream_off(tmp_path: Path) -> None:
    interlaced = _make_interlaced_png(tmp_path)

    assert main(["--force", str(interlaced)]) == 0

    assert_png_path(interlaced)
    assert _ihdr_interlace_method(interlaced.read_bytes()) == 0


def test_cli_nx_defaults_interlace_to_keep_unless_overridden(tmp_path: Path) -> None:
    interlaced = _make_interlaced_png(tmp_path)

    assert parse_options(["--nx", str(interlaced)]).interlace is oxipng.Interlacing.keep
    assert parse_options(["--nx", "-i", "off", str(interlaced)]).interlace is oxipng.Interlacing.off
    assert main(["--nx", "--force", str(interlaced)]) == 0
    assert _ihdr_interlace_method(interlaced.read_bytes()) == 1


@pytest.mark.parametrize(
    ("flag_value", "expected_method"),
    [
        ("off", 0),
        ("0", 0),
        ("on", 1),
        ("1", 1),
    ],
)
def test_cli_interlace_values_set_expected_mode(
    flag_value: str,
    expected_method: int,
    tmp_path: Path,
) -> None:
    source = _make_interlaced_png(tmp_path) if expected_method == 0 else tmp_path / "plain.png"
    if not source.exists():
        source.write_bytes(make_png_bytes())

    assert main(["-i", flag_value, "--force", str(source)]) == 0

    assert_png_path(source)
    assert _ihdr_interlace_method(source.read_bytes()) == expected_method


@pytest.mark.parametrize(
    ("args", "expects_text_chunk"),
    [
        (["-s"], False),
        (["--strip", "safe"], False),
        (["--strip", "all"], False),
        (["--strip", "none"], True),
        (["--strip", "tEXt"], False),
        (["--keep", "tEXt"], True),
        (["--keep", "display"], False),
        (["--keep", "tEXt,display"], True),
    ],
)
def test_cli_strip_and_keep_modes(
    args: list[str],
    expects_text_chunk: bool,
    png_path: Path,
) -> None:
    assert b"tEXt" in png_chunk_names(png_path.read_bytes())

    assert main([*args, "--force", str(png_path)]) == 0

    assert_png_path(png_path)
    assert (b"tEXt" in png_chunk_names(png_path.read_bytes())) is expects_text_chunk


def test_cli_filters_zc_reductions_scale16_backup_and_max_raw_size(
    png_path: Path,
) -> None:
    original = png_path.read_bytes()
    code = main(
        [
            "-o",
            "2",
            "--zc",
            "9",
            "-f",
            "0-3",
            "--nb",
            "--nc",
            "--np",
            "--ng",
            "--nz",
            "--scale16",
            "--backup",
            "--force",
            "--max-raw-size",
            "10MiB",
            "--timeout",
            "10",
            "--sequential",
            str(png_path),
        ]
    )

    assert code == 0
    assert_png_path(png_path)
    assert png_path.with_name(f"{png_path.name}.bak").read_bytes() == original


def test_cli_max_raw_size_rejects_oversized_image(
    png_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--max-raw-size", "16", str(png_path)]) == 1
    assert f"oxipng-py: {png_path}:" in capsys.readouterr().err


def test_cli_forwards_all_flags_to_optimize(
    monkeypatch: pytest.MonkeyPatch,
    png_path: Path,
    tmp_path: Path,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def fake_optimize(*args: object, **kwargs: object) -> None:
        calls.append((args, kwargs))

    monkeypatch.setattr(oxipng, "optimize", fake_optimize)
    output = tmp_path / "forwarded.png"

    code = main(
        [
            "-o",
            "4",
            "--out",
            str(output),
            "--strip",
            "none",
            "-i",
            "keep",
            "-f",
            "0,1,5",
            "-a",
            "--scale16",
            "-z",
            "-p",
            "--backup",
            "--nb",
            "--nc",
            "--np",
            "--ng",
            "--nz",
            "--fast",
            "--fix",
            "--force",
            "--timeout",
            "2.5",
            "--max-raw-size",
            "2MB",
            "-q",
            str(png_path),
        ]
    )

    assert code == 0
    assert len(calls) == 1
    pos_args, kwargs = calls[0]
    assert pos_args == (png_path, output)
    assert kwargs == {
        "level": 4,
        "interlace": oxipng.Interlacing.keep,
        "strip": oxipng.StripChunks.none,
        "deflate": oxipng.Deflater.zopfli,
        "filter": ("0", "1", "5"),
        "fix_errors": True,
        "force": True,
        "backup": True,
        "preserve_attrs": True,
        "optimize_alpha": True,
        "bit_depth_reduction": False,
        "color_type_reduction": False,
        "palette_reduction": False,
        "grayscale_reduction": False,
        "idat_recoding": False,
        "scale_16": True,
        "fast_evaluation": True,
        "timeout": 2.5,
        "max_decompressed_size": 2_000_000,
    }


def test_cli_default_flags_preserve_preset_defaults(
    monkeypatch: pytest.MonkeyPatch,
    png_path: Path,
) -> None:
    calls: list[dict[str, object]] = []

    def fake_optimize(*_args: object, **kwargs: object) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(oxipng, "optimize", fake_optimize)

    assert main(["-q", str(png_path)]) == 0
    assert calls == [
        {
            "level": 2,
            "interlace": oxipng.Interlacing.off,
            "strip": None,
            "deflate": None,
            "filter": None,
            "fix_errors": False,
            "force": False,
            "backup": False,
            "preserve_attrs": False,
            "optimize_alpha": None,
            "bit_depth_reduction": None,
            "color_type_reduction": None,
            "palette_reduction": None,
            "grayscale_reduction": None,
            "idat_recoding": None,
            "scale_16": None,
            "fast_evaluation": None,
            "timeout": None,
            "max_decompressed_size": None,
        }
    ]


def test_cli_stdin_to_stdout_and_stdin_to_out(
    monkeypatch: pytest.MonkeyPatch,
    png_bytes: bytes,
    tmp_path: Path,
) -> None:
    stdin = _ByteStream(png_bytes)
    stdout = _ByteStream()
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)

    assert main(["-s", "-"]) == 0
    out_bytes = stdout.buffer.getvalue()
    assert_png_structure(out_bytes)
    assert b"tEXt" not in png_chunk_names(out_bytes)

    stdin_out = _ByteStream(png_bytes)
    monkeypatch.setattr(sys, "stdin", stdin_out)
    target = tmp_path / "from-stdin.png"
    assert main(["-s", "-q", "--out", str(target), "-"]) == 0
    assert_png_path(target)
    assert b"tEXt" not in png_chunk_names(target.read_bytes())


def test_cli_file_to_stdout_keeps_input_and_emits_only_png(
    monkeypatch: pytest.MonkeyPatch,
    png_path: Path,
) -> None:
    original = png_path.read_bytes()
    stdout = _ByteStream()
    monkeypatch.setattr(sys, "stdout", stdout)

    assert main(["-s", "--stdout", str(png_path)]) == 0

    emitted = stdout.buffer.getvalue()
    assert_png_structure(emitted)
    assert b"tEXt" not in png_chunk_names(emitted)
    assert png_path.read_bytes() == original


def test_cli_dry_run_does_not_modify_file_and_reports_summary(
    png_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original = png_path.read_bytes()

    assert main(["-d", "-s", str(png_path)]) == 0

    out = capsys.readouterr().out
    assert png_path.read_bytes() == original
    assert "Files processed: 1/1" in out
    assert "Dry run, no changes saved" in out


def test_cli_recursive_and_output_dir(tmp_path: Path) -> None:
    src = tmp_path / "input"
    nested = src / "nested"
    nested.mkdir(parents=True)
    first = src / "one.png"
    second = nested / "two.APNG"
    ignored = nested / "notes.txt"
    first.write_bytes(make_png_bytes())
    second.write_bytes(make_png_bytes())
    ignored.write_text("ignore me", encoding="utf-8")
    out_dir = tmp_path / "out" / "nested-created"

    assert main(["-r", "-s", "--dir", str(out_dir), str(src)]) == 0

    assert_png_path(out_dir / "one.png")
    assert_png_path(out_dir / "two.APNG")
    assert not (out_dir / "notes.txt").exists()


def test_cli_recursive_empty_directory_returns_3(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    assert main(["-r", "-q", str(empty_dir)]) == 3


def test_cli_dir_rejects_existing_regular_file(
    png_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    not_a_dir = tmp_path / "file.txt"
    not_a_dir.write_text("existing", encoding="utf-8")

    assert main(["--dir", str(not_a_dir), str(png_path)]) == 1
    assert "existing file (not a directory)" in capsys.readouterr().err


def test_cli_quiet_verbose_and_json_output(
    png_path: Path,
    corrupt_png_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["-q", str(png_path)]) == 0
    assert capsys.readouterr().out == ""

    assert main(["-v", "-d", str(png_path)]) == 0
    verbose_out = capsys.readouterr().out
    assert "oxipng-py " in verbose_out
    assert str(png_path) in verbose_out
    assert "--------------------" in verbose_out

    assert main(["-j", "-d", str(corrupt_png_path), str(png_path)]) == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert len(payload["results"]) == 2
    assert payload["results"][0]["status"] == "error"
    assert payload["results"][0]["input"] == str(corrupt_png_path)
    assert payload["results"][1]["status"] == "success"
    assert payload["results"][1]["output"] is None
    assert payload["results"][1]["insize"] > 0


def test_cli_format_bytes_units() -> None:
    assert format_bytes(512, include_raw=True) == "512 bytes"
    assert format_bytes(2048, include_raw=True) == "2.00 KiB (2048 bytes)"
    assert format_bytes(800_000, include_raw=False) == "781 KiB"
    assert format_bytes(12_500_000, include_raw=False) == "11.9 MiB"
    assert format_bytes(2_000_000_000, include_raw=False) == "1.86 GiB"


def test_cli_parse_options_returns_frozen_dataclass() -> None:
    options = parse_options(["-o", "max", "image.png"])

    assert isinstance(options, CliOptions)
    assert options.level == 6
    assert options.files == ("image.png",)
    assert options.interlace is oxipng.Interlacing.off
    with pytest.raises(AttributeError):
        cast("Any", options).level = 1


@pytest.mark.parametrize(
    ("raw_level", "expected"),
    [("0", 0), ("1", 1), ("2", 2), ("3", 3), ("4", 4), ("5", 5), ("6", 6), ("max", 6)],
)
def test_cli_accepts_ascii_levels(raw_level: str, expected: int) -> None:
    assert parse_options(["-o", raw_level, "image.png"]).level == expected


@pytest.mark.parametrize(
    "args",
    [
        ["-o", "7", "a.png"],
        ["-o", "-1", "a.png"],
        ["-o", "02", "a.png"],
        # Superscript two and Arabic-Indic digit two must not pass ASCII-only level check.
        ["-o", "\u00b2", "a.png"],
        ["-o", "\u0662", "a.png"],
        ["--out", "o.png", "a.png", "b.png"],
        ["--stdout", "a.png", "b.png"],
        ["--out", "o.png", "--dir", "d", "a.png"],
        ["--stdout", "--json", "a.png"],
        ["--json", "-"],
        ["--dir", "d", "-"],
        ["--backup", "-"],
        ["--backup", "--stdout", "a.png"],
        ["--backup", "-d", "a.png"],
        ["-s", "--strip", "all", "a.png"],
        ["-s", "--keep", "tEXt", "a.png"],
        ["--strip", "safe,tEXt", "a.png"],
        ["--strip", "IHDR", "a.png"],
        ["--strip", "bad", "a.png"],
        ["--keep", "IDAT", "a.png"],
        ["-i", "2", "a.png"],
        ["-f", "10", "a.png"],
        ["-f", "5-2", "a.png"],
        ["-f", "1,1", "a.png"],
        ["-f", "abc", "a.png"],
        ["--zc", "13", "a.png"],
        ["-z", "--zc", "5", "a.png"],
        ["--zi", "10", "a.png"],
        ["-z", "--zi", "0", "a.png"],
        ["-z", "--zi", "256", "a.png"],
        ["-v", "-q", "a.png"],
        ["--timeout", "-1", "a.png"],
        ["--timeout", "nan", "a.png"],
        ["--timeout", "inf", "a.png"],
        ["--timeout", "-inf", "a.png"],
        ["--timeout", "1e20", "a.png"],
        ["--timeout", "abc", "a.png"],
        ["--max-raw-size", "10XB", "a.png"],
        ["--max-raw-size", "-5", "a.png"],
    ],
)
def test_cli_rejects_invalid_arguments(args: list[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(args)

    assert exc_info.value.code == 2


def test_cli_optimizes_multiple_files_successfully(tmp_path: Path) -> None:
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    first.write_bytes(make_png_bytes())
    second.write_bytes(make_png_bytes())

    assert main(["-s", str(first), str(second)]) == 0

    for path in (first, second):
        assert_png_path(path)
        assert b"tEXt" not in png_chunk_names(path.read_bytes())


def test_cli_parallel_multi_file_preserves_order_and_matches_sequential(
    tmp_path: Path,
    corrupt_png_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    inputs = [tmp_path / f"img-{i}.png" for i in range(4)]
    for path in inputs:
        path.write_bytes(make_png_bytes())
    ordered = [inputs[0], corrupt_png_path, inputs[1], inputs[2], inputs[3]]
    argv = ["-j", "-d", *(str(p) for p in ordered)]

    assert main(argv) == 1
    parallel_payload = json.loads(capsys.readouterr().out)
    assert main(["--sequential", *argv]) == 1
    sequential_payload = json.loads(capsys.readouterr().out)

    assert parallel_payload == sequential_payload
    assert [entry["input"] for entry in parallel_payload["results"]] == [str(p) for p in ordered]


def test_cli_multi_file_runs_concurrently_unless_sequential(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = tmp_path / "one.png"
    second = tmp_path / "two.png"
    first.write_bytes(make_png_bytes())
    second.write_bytes(make_png_bytes())
    barrier = threading.Barrier(2)

    def parallel_analyze(path: Path, **_kwargs: object) -> oxipng.OptimizationResult:
        barrier.wait(timeout=5.0)
        return real_analyze(path)

    real_analyze = oxipng.analyze
    monkeypatch.setattr(oxipng, "analyze", parallel_analyze)
    assert main(["-d", "-q", str(first), str(second)]) == 0

    active = 0
    max_active = 0
    lock = threading.Lock()

    def tracking_analyze(path: Path, **_kwargs: object) -> oxipng.OptimizationResult:
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        try:
            return real_analyze(path)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(oxipng, "analyze", tracking_analyze)
    assert main(["--sequential", "-d", "-q", str(first), str(second)]) == 0
    assert max_active == 1


def test_cli_reports_failures_and_keeps_going(
    png_path: Path,
    corrupt_png_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["-s", str(corrupt_png_path), str(png_path)]) == 1

    err = capsys.readouterr().err
    assert f"oxipng-py: {corrupt_png_path}:" in err
    assert_png_path(png_path)
    assert b"tEXt" not in png_chunk_names(png_path.read_bytes())


def test_cli_reports_missing_file_and_directory_inputs(
    png_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "does-not-exist.png"
    directory = tmp_path / "subdir"
    directory.mkdir()

    assert main(["-s", str(missing), str(directory), str(png_path)]) == 1

    err = capsys.readouterr().err
    assert f"oxipng-py: {missing}:" in err
    assert f"oxipng-py: {directory}:" in err
    assert_png_path(png_path)
    assert b"tEXt" not in png_chunk_names(png_path.read_bytes())


def test_cli_python_m_oxipng_executes_module_entry_point(png_path: Path, tmp_path: Path) -> None:
    output = tmp_path / "module-out.png"

    version = subprocess.run(
        [sys.executable, "-m", "oxipng", "-V"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert version.returncode == 0
    assert version.stdout.strip().startswith("oxipng-py ")

    run = subprocess.run(  # noqa: S603 - fixed CLI invocation without shell.
        [sys.executable, "-m", "oxipng", "-s", "--out", str(output), str(png_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0
    assert_png_path(output)
    assert b"tEXt" not in png_chunk_names(output.read_bytes())


def test_cli_installed_console_script_executes_and_does_not_export_oxipng(
    png_path: Path,
    tmp_path: Path,
) -> None:
    scripts_dir = str(Path(sys.executable).parent)
    script = shutil.which("oxipng-py", path=scripts_dir)
    assert script is not None, f"oxipng-py console script missing from {scripts_dir}"
    assert shutil.which("oxipng", path=scripts_dir) is None

    output = tmp_path / "script-out.png"
    run = subprocess.run(  # noqa: S603 - fixed CLI invocation without shell.
        [script, "-s", "--out", str(output), str(png_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0
    assert_png_path(output)
    assert b"tEXt" not in png_chunk_names(output.read_bytes())


def _extract_local_cli_surface() -> LocalCliSurface:
    parser = build_parser()
    actions = parser._actions
    positionals = tuple(str(a.dest) for a in actions if not a.option_strings)
    option_groups = {
        tuple(sorted(a.option_strings)): a.nargs != 0 for a in actions if a.option_strings
    }
    option_values = {
        "--opt": tuple(LEVEL_VALUES),
        "--interlace": tuple(INTERLACE_VALUES),
        "--strip": tuple(STRIP_PRESETS),
    }
    return LocalCliSurface(
        positionals=positionals,
        option_groups=option_groups,
        option_values=option_values,
        option_ranges={"--zc": f"0..={MAX_ZC_LEVEL}"},
        display_chunks=DISPLAY_CHUNKS,
    )


def test_cli_parity_matches_upstream_cargo_crate() -> None:
    upstream_cli = parse_upstream_cli(find_upstream_crate_dir())
    local_cli = _extract_local_cli_surface()
    manifest = load_manifest(current_manifest_path())

    assert validate_local_cli(upstream_cli, local_cli, manifest) == []

    all_local_flags = {flag for group in local_cli.option_groups for flag in group}
    for omitted in ("-t", "--threads", "--brute-level", "--brute-lines", "--ziwi", "-c", "--check"):
        assert omitted not in all_local_flags
    assert "--backup" in all_local_flags
    assert "none" in local_cli.option_values["--strip"]


def test_cli_parity_detects_local_drift_and_disallowed_flags() -> None:
    upstream_cli = parse_upstream_cli(find_upstream_crate_dir())
    local_cli = _extract_local_cli_surface()
    manifest = load_manifest(current_manifest_path())
    mutated_groups = dict(local_cli.option_groups)
    del mutated_groups[("--fast",)]
    mutated_groups[("--extra",)] = False
    mutated_groups[("--threads",)] = True
    mutated_groups[("--check",)] = False
    drifted = LocalCliSurface(
        positionals=local_cli.positionals,
        option_groups=mutated_groups,
        option_values={**local_cli.option_values, "--strip": ("safe", "all")},
        option_ranges={"--zc": "0..=9"},
        display_chunks=("sRGB",),
    )

    errors = validate_local_cli(upstream_cli, drifted, manifest)

    assert any("missing local flag group: ('--fast',)" in err for err in errors)
    assert any("undocumented local flag group: ('--extra',)" in err for err in errors)
    assert any("omitted CLI flag present locally: --threads" in err for err in errors)
    assert any("absent CLI flag present locally: --check" in err for err in errors)
    assert any("value mismatch for --strip" in err for err in errors)
    assert any("range mismatch for --zc" in err for err in errors)
    assert any("display chunks mismatch" in err for err in errors)


def test_cli_batch_optimize_work_count() -> None:
    assert measure_cli_batch_optimize() == {
        "optimize.a.png": 1,
        "optimize.b.png": 1,
        "optimize.c.png": 1,
        "optimize.d.png": 1,
        "optimize.total": 4,
    }
