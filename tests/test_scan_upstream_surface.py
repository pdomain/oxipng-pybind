"""Tests for upstream surface scanning."""

import json
from pathlib import Path
from typing import cast

import pytest

from scripts.scan_upstream_surface import (
    LocalCliSurface,
    UpstreamSurface,
    append_generated_docs,
    compare_cli_surface,
    compare_surface,
    current_manifest_path,
    find_upstream_crate_dir,
    has_new_unexposed,
    load_manifest,
    load_rustdoc_json,
    parse_cli_rs,
    parse_upstream_cli,
    parse_upstream_surface,
    pr_body,
    public_items_from_rustdoc_json,
    rustdoc_json_command,
    validate_local_cli,
    write_outputs,
)
from scripts.scan_upstream_surface import main as scan_main
from tests.helpers.automation import RecordedRun, RunRecorder


def rustdoc_fixture() -> dict[str, object]:
    return {
        "root": 0,
        "index": {
            "0": {
                "name": "oxipng",
                "visibility": "public",
                "inner": {"module": {"items": [1, 2, 3, 4, 5, 6, 18]}},
            },
            "1": {
                "name": "optimize",
                "visibility": "public",
                "inner": {"function": {"header": {"is_const": False, "is_async": False}}},
            },
            "2": {
                "name": "default_options",
                "visibility": "public",
                "inner": {"function": {"header": {"is_const": True, "is_async": False}}},
            },
            "3": {
                "name": "optimize_async",
                "visibility": "public",
                "inner": {"function": {"header": {"is_const": False, "is_async": True}}},
            },
            "4": {
                "name": "private_fn",
                "visibility": "default",
                "inner": {"function": {"header": {"is_const": False, "is_async": False}}},
            },
            "5": {
                "name": "crate_fn",
                "visibility": {"restricted": {"parent": 0, "path": "crate"}},
                "inner": {"function": {"header": {"is_const": False, "is_async": False}}},
            },
            "6": {
                "name": "Options",
                "visibility": "public",
                "inner": {"struct": {"kind": {"plain": {"fields": [7, 8]}}}},
            },
            "7": {"name": "fix_errors", "visibility": "public", "inner": {"struct_field": []}},
            "8": {
                "name": "private_field",
                "visibility": "default",
                "inner": {"struct_field": []},
            },
            "9": {
                "name": "FilterStrategy",
                "visibility": "public",
                "inner": {"enum": {"variants": [10, 11]}},
            },
            "10": {
                "name": "Basic",
                "visibility": "public",
                "inner": {"variant": {"kind": "plain"}},
            },
            "11": {
                "name": "Predefined",
                "visibility": "public",
                "inner": {"variant": {"kind": "tuple"}},
            },
            "12": {
                "name": "ColorType",
                "visibility": "public",
                "inner": {"enum": {"variants": [13]}},
            },
            "13": {
                "name": "RGB",
                "visibility": "public",
                "inner": {"variant": {"kind": "plain"}},
            },
            "14": {
                "name": "MAX_IDAT_SIZE",
                "visibility": "public",
                "inner": {"constant": {"type": "usize"}},
            },
            "15": {
                "name": "VERSION",
                "visibility": "public",
                "inner": {"static": {"type": "&'static str"}},
            },
            "16": {
                "name": "Optimizer",
                "visibility": "public",
                "inner": {"type_alias": {"type": "Options"}},
            },
            "17": {"name": "RowLike", "visibility": "public", "inner": {"trait": {}}},
            "18": {
                "name": "optimize_from_memory",
                "visibility": "public",
                "inner": {"function": {"header": {"is_const": False, "is_async": False}}},
            },
        },
    }


def test_public_items_from_rustdoc_json_classifies_public_surface() -> None:
    surface = public_items_from_rustdoc_json(rustdoc_fixture())

    assert surface.options_fields == ["fix_errors"]
    assert surface.enums["FilterStrategy"] == ["Basic", "Predefined"]
    assert surface.enums["ColorType"] == ["RGB"]
    assert surface.functions == [
        "default_options",
        "optimize",
        "optimize_async",
        "optimize_from_memory",
    ]
    assert surface.types == ["ColorType", "FilterStrategy", "Optimizer", "Options", "RowLike"]
    assert surface.constants == ["MAX_IDAT_SIZE", "VERSION"]
    assert "private_fn" not in surface.functions
    assert "crate_fn" not in surface.functions


def test_rustdoc_json_command_uses_nightly_rustdoc_json_flags(tmp_path: Path) -> None:
    command = rustdoc_json_command(tmp_path)

    assert command[:4] == ["rustup", "run", "nightly", "cargo"]
    assert command[4:6] == ["rustdoc", "--lib"]
    assert "--no-deps" not in command
    assert command[-4:] == ["--", "-Z", "unstable-options", "--output-format=json"]
    assert command[command.index("--manifest-path") + 1] == str(tmp_path / "Cargo.toml")


def test_load_rustdoc_json_runs_command_and_loads_crate_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "oxipng"\n', encoding="utf-8")
    doc_dir = tmp_path / "target" / "doc"
    doc_dir.mkdir(parents=True)
    expected: dict[str, object] = {"index": {}}
    (doc_dir / "oxipng.json").write_text(json.dumps(expected), encoding="utf-8")
    recorder = RunRecorder()

    monkeypatch.setattr("scripts.scan_upstream_surface.subprocess.run", recorder)

    assert load_rustdoc_json(tmp_path) == expected
    assert recorder.calls == [RecordedRun(rustdoc_json_command(tmp_path), cwd=tmp_path, check=True)]


def test_parse_upstream_surface_uses_rustdoc_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_load(crate_dir: Path) -> dict[str, object]:
        assert crate_dir == tmp_path
        return rustdoc_fixture()

    monkeypatch.setattr("scripts.scan_upstream_surface.load_rustdoc_json", fake_load)

    surface = parse_upstream_surface(tmp_path)

    assert surface.options_fields == ["fix_errors"]
    assert "optimize" in surface.functions


def test_scan_upstream_surface_tracks_color_type_and_bit_depth(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    manifest = {
        "upstream_version": "test",
        "options": {"exposed": {"force": "Options.force"}},
        "functions": {"exposed": ["optimize", "optimize_from_memory"]},
        "enums": {
            "FilterStrategy": {"unexposed": {"MinSum": "known"}},
            "RowFilter": {"unexposed": {"None": "known"}},
            "StripChunks": {"unexposed": {"None": "known"}},
            "Deflater": {"unexposed": {"Libdeflater": "known"}},
            "ColorType": {"unexposed": {"Grayscale": "known", "RGB": "known"}},
            "BitDepth": {"unexposed": {"One": "known", "Eight": "known"}},
        },
    }

    def fake_load(crate_dir: Path) -> dict[str, object]:
        assert crate_dir == upstream
        return {
            "root": 0,
            "index": {
                "1": {"name": "optimize", "visibility": "public", "inner": {"function": {}}},
                "2": {
                    "name": "optimize_from_memory",
                    "visibility": "public",
                    "inner": {"function": {}},
                },
                "3": {
                    "name": "Options",
                    "visibility": "public",
                    "inner": {"struct": {"kind": {"plain": {"fields": [4]}}}},
                },
                "4": {"name": "force", "visibility": "public", "inner": {"struct_field": []}},
                "5": {
                    "name": "FilterStrategy",
                    "visibility": "public",
                    "inner": {"enum": {"variants": [6]}},
                },
                "6": {"name": "MinSum", "visibility": "public", "inner": {"variant": {}}},
                "7": {
                    "name": "RowFilter",
                    "visibility": "public",
                    "inner": {"enum": {"variants": [8]}},
                },
                "8": {"name": "None", "visibility": "public", "inner": {"variant": {}}},
                "9": {
                    "name": "StripChunks",
                    "visibility": "public",
                    "inner": {"enum": {"variants": [10]}},
                },
                "10": {"name": "None", "visibility": "public", "inner": {"variant": {}}},
                "11": {
                    "name": "Deflater",
                    "visibility": "public",
                    "inner": {"enum": {"variants": [12]}},
                },
                "12": {"name": "Libdeflater", "visibility": "public", "inner": {"variant": {}}},
                "13": {
                    "name": "ColorType",
                    "visibility": "public",
                    "inner": {"enum": {"variants": [14, 15, 16]}},
                },
                "14": {"name": "Grayscale", "visibility": "public", "inner": {"variant": {}}},
                "15": {"name": "RGB", "visibility": "public", "inner": {"variant": {}}},
                "16": {"name": "NewColor", "visibility": "public", "inner": {"variant": {}}},
                "17": {
                    "name": "BitDepth",
                    "visibility": "public",
                    "inner": {"enum": {"variants": [18, 19, 20]}},
                },
                "18": {"name": "One", "visibility": "public", "inner": {"variant": {}}},
                "19": {"name": "Eight", "visibility": "public", "inner": {"variant": {}}},
                "20": {"name": "ThirtyTwo", "visibility": "public", "inner": {"variant": {}}},
            },
        }

    monkeypatch.setattr("scripts.scan_upstream_surface.load_rustdoc_json", fake_load)

    surface = parse_upstream_surface(upstream)
    report = compare_surface(surface, manifest)

    assert report["enums"]["ColorType"]["new_upstream_variants"] == ["NewColor"]
    assert report["enums"]["BitDepth"]["new_upstream_variants"] == ["ThirtyTwo"]


def test_parse_upstream_surface_requires_checkout_and_public_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(FileNotFoundError, match="upstream checkout not found"):
        parse_upstream_surface(tmp_path / "missing")

    tmp_path.mkdir(exist_ok=True)

    def fake_load(_crate_dir: Path) -> dict[str, object]:
        fixture = rustdoc_fixture()
        index = cast("dict[str, object]", fixture["index"])
        del index["1"]
        return fixture

    monkeypatch.setattr("scripts.scan_upstream_surface.load_rustdoc_json", fake_load)

    with pytest.raises(ValueError, match="required function not found: optimize"):
        parse_upstream_surface(tmp_path)


def test_compare_surface_reports_new_and_removed_items() -> None:
    manifest = {
        "upstream_version": "10.1.1",
        "functions": {"exposed": ["optimize", "optimize_from_memory"]},
        "options": {
            "exposed": {"fix_errors": "Options.fix_errors", "missing": "Options.missing"},
            "unexposed": {},
        },
        "enums": {"Deflater": {"exposed": {"Libdeflater": "Deflater::Libdeflater"}}},
    }
    surface = UpstreamSurface(
        options_fields=["fix_errors"],
        enums={"Deflater": ["Libdeflater"]},
        functions=["optimize", "optimize_from_memory"],
    )
    report = compare_surface(surface, manifest)

    assert "missing" in report["removed_exposed_options"]
    assert report["blocking"] is True


def test_compare_surface_handles_malformed_manifest_tables() -> None:
    surface = UpstreamSurface(
        options_fields=["force"],
        enums={"Deflater": ["Libdeflater"]},
        functions=["optimize"],
    )
    manifest: dict[str, object] = {
        "upstream_version": "test",
        "functions": {"exposed": ["optimize", "missing"]},
        "options": {"exposed": [], "unexposed": []},
        "enums": {"Deflater": {"exposed": [], "unexposed": []}},
    }

    report = compare_surface(surface, manifest)

    assert report["new_upstream_options"] == ["force"]
    assert report["missing_expected_functions"] == ["missing"]
    assert report["enums"]["Deflater"]["new_upstream_variants"] == ["Libdeflater"]
    assert report["blocking"] is True


def test_write_outputs_are_deterministic(tmp_path: Path) -> None:
    report: dict[str, object] = {
        "upstream_version": "10.1.1",
        "new_upstream_options": [],
        "removed_exposed_options": [],
        "missing_expected_functions": [],
        "manifest_options_not_found": [],
        "enums": {},
        "blocking": False,
    }

    write_outputs(report, tmp_path)

    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["blocking"] is False
    assert "No upstream surface changes" in (tmp_path / "pr-body-section.md").read_text(
        encoding="utf-8"
    )


def test_pr_body_distinguishes_blocking_and_new_unexposed_surface() -> None:
    blocking_report: dict[str, object] = {
        "upstream_version": "10.1.1",
        "new_upstream_options": [],
        "enums": {},
        "blocking": True,
    }
    new_unexposed_report: dict[str, object] = {
        "upstream_version": "10.1.1",
        "new_upstream_options": ["force"],
        "enums": {"Deflater": {"new_upstream_variants": []}},
        "blocking": False,
    }

    assert has_new_unexposed(blocking_report) is False
    assert "Blocking exposed-surface changes" in pr_body(blocking_report)
    assert has_new_unexposed(new_unexposed_report) is True
    assert "documented as unexposed" in pr_body(new_unexposed_report)


def test_append_generated_docs_updates_docs_once(tmp_path: Path) -> None:
    docs = tmp_path / "docs" / "architecture"
    docs.mkdir(parents=True)
    for name in ("api-compatibility.md", "options-surface.md"):
        (docs / name).write_text(f"# {name}\n", encoding="utf-8")
    report: dict[str, object] = {
        "upstream_version": "10.2.0",
        "new_upstream_options": ["force"],
        "enums": {"Deflater": {"new_upstream_variants": ["Zopfli"]}},
        "blocking": False,
    }

    append_generated_docs(report, tmp_path)
    append_generated_docs(report, tmp_path)

    api_text = (docs / "api-compatibility.md").read_text(encoding="utf-8")
    options_text = (docs / "options-surface.md").read_text(encoding="utf-8")
    assert api_text.count("### oxipng 10.2.0") == 1
    assert options_text.count("`Deflater::Zopfli`") == 1
    assert not (tmp_path / "CHANGELOG.md").exists()


def test_append_generated_docs_updates_existing_changelog_once(tmp_path: Path) -> None:
    docs = tmp_path / "docs" / "architecture"
    docs.mkdir(parents=True)
    for name in ("api-compatibility.md", "options-surface.md"):
        (docs / name).write_text(f"# {name}\n", encoding="utf-8")
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("# Changelog\n\n## Release Notes\n", encoding="utf-8")
    report: dict[str, object] = {
        "upstream_version": "10.2.0",
        "new_upstream_options": ["force"],
        "enums": {"Deflater": {"new_upstream_variants": []}},
        "blocking": False,
    }

    append_generated_docs(report, tmp_path)
    append_generated_docs(report, tmp_path)

    changelog_text = changelog.read_text(encoding="utf-8")
    assert changelog_text.count("Documented new unexposed upstream surface") == 1


def test_append_generated_docs_skips_when_report_has_no_new_surface(tmp_path: Path) -> None:
    docs = tmp_path / "docs" / "architecture"
    docs.mkdir(parents=True)
    api = docs / "api-compatibility.md"
    api.write_text("# API\n", encoding="utf-8")
    options = docs / "options-surface.md"
    options.write_text("# Options\n", encoding="utf-8")
    report: dict[str, object] = {
        "upstream_version": "10.2.0",
        "new_upstream_options": [],
        "enums": {},
        "blocking": False,
    }

    append_generated_docs(report, tmp_path)

    assert api.read_text(encoding="utf-8") == "# API\n"
    assert options.read_text(encoding="utf-8") == "# Options\n"
    assert not (tmp_path / "CHANGELOG.md").exists()


def test_append_generated_docs_emits_markdownlint_clean_sections(tmp_path: Path) -> None:
    """Generated version sections must satisfy MD022 (blanks around headings) and
    MD032 (blanks around lists) so markdownlint passes in the bump workflow."""
    docs = tmp_path / "docs" / "architecture"
    docs.mkdir(parents=True)
    for name in ("api-compatibility.md", "options-surface.md"):
        (docs / name).write_text(f"# {name}\n\nExisting content.\n", encoding="utf-8")
    report: dict[str, object] = {
        "upstream_version": "10.2.0",
        "new_upstream_options": ["force"],
        "enums": {"InFile": {"new_upstream_variants": ["Path"]}},
        "blocking": False,
    }

    append_generated_docs(report, tmp_path)

    for name in ("api-compatibility.md", "options-surface.md"):
        text = (docs / name).read_text(encoding="utf-8")
        heading_pos = text.index("### oxipng 10.2.0")
        # MD022: blank line must follow the heading (heading line ends, then blank line before list)
        after_heading = text[heading_pos + len("### oxipng 10.2.0") :]
        assert after_heading.startswith("\n\n"), (
            f"{name}: heading must be followed by a blank line (MD022); got {after_heading[:20]!r}"
        )
        # MD032: blank line must precede the list (blank line before first bullet)
        first_bullet_pos = text.index("\n- `")
        char_before_bullet = text[first_bullet_pos - 1 : first_bullet_pos]
        assert char_before_bullet == "\n", f"{name}: list must be preceded by a blank line (MD032)"
        # MD032: blank line must follow the list (blank line after last bullet)
        last_bullet_end = text.rindex("\n- `")
        rest_after_last_bullet = text[last_bullet_end + 1 :]
        last_bullet_line_end = rest_after_last_bullet.index("\n")
        after_list = rest_after_last_bullet[last_bullet_line_end + 1 :]
        assert after_list == "" or after_list.startswith("\n"), (
            f"{name}: list must be followed by a blank line or end of file (MD032)"
        )


def test_png_error_infile_outfile_variants_are_fully_unexposed() -> None:
    """PngError, InFile, OutFile variants must all appear in [enums.<Name>.unexposed]
    so the scan never flags them as new untracked surface after an upstream bump.

    Drive with a synthetic surface (no network / rustdoc required).
    """
    png_error_variants = [
        "APNGOutOfOrder",
        "C2PAMetadataPreventsChanges",
        "CRCMismatch",
        "ChunkMissing",
        "DeflatedDataTooLong",
        "IncorrectDataLength",
        "InflatedDataTooLong",
        "InvalidData",
        "InvalidDepthForType",
        "NotPNG",
        "Other",
        "ReadFailed",
        "TruncatedData",
        "WriteFailed",
    ]
    surface = UpstreamSurface(
        options_fields=[],
        enums={
            "PngError": png_error_variants,
            "InFile": ["Path", "StdIn"],
            "OutFile": ["None", "Path", "StdOut"],
        },
        functions=["optimize", "optimize_from_memory"],
    )

    # Manifest exactly as it stands before this task: [exceptions] exposed = ["PngError"]
    # but NO [enums.PngError.unexposed], [enums.InFile.*], or [enums.OutFile.*] tables.
    manifest_without_unexposed_tables: dict[str, object] = {
        "upstream_version": "10.1.1",
        "functions": {"exposed": ["optimize", "optimize_from_memory"]},
        "exceptions": {"exposed": ["PngError"]},
        "enums": {},
    }

    report_before = compare_surface(surface, manifest_without_unexposed_tables)

    # Before the fix: the scan DOES flag these as new (all three lists are non-empty).
    assert report_before["enums"]["PngError"]["new_upstream_variants"] == sorted(png_error_variants)
    assert report_before["enums"]["InFile"]["new_upstream_variants"] == ["Path", "StdIn"]
    assert report_before["enums"]["OutFile"]["new_upstream_variants"] == ["None", "Path", "StdOut"]

    # Manifest WITH the [enums.<Name>.unexposed] tables added (the fix).
    manifest_with_unexposed_tables: dict[str, object] = {
        "upstream_version": "10.1.1",
        "functions": {"exposed": ["optimize", "optimize_from_memory"]},
        "exceptions": {"exposed": ["PngError"]},
        "enums": {
            "PngError": {
                "unexposed": dict.fromkeys(
                    png_error_variants,
                    "PngError is surfaced as a single flat Python exception; individual variants are not discriminated in the Python API.",
                )
            },
            "InFile": {
                "unexposed": {
                    "Path": "input handled via file path / bytes; InFile enum not exposed to Python",
                    "StdIn": "stdio unsupported (see [notes].stdio)",
                }
            },
            "OutFile": {
                "unexposed": {
                    "None": "used internally by analyze() dry-run, OutFile enum not exposed",
                    "Path": "output handled via file path; OutFile enum not exposed",
                    "StdOut": "stdio unsupported (see [notes].stdio)",
                }
            },
        },
    }

    report_after = compare_surface(surface, manifest_with_unexposed_tables)

    # After the fix: no variants are flagged as new untracked surface.
    assert report_after["enums"]["PngError"]["new_upstream_variants"] == []
    assert report_after["enums"]["InFile"]["new_upstream_variants"] == []
    assert report_after["enums"]["OutFile"]["new_upstream_variants"] == []
    assert has_new_unexposed(report_after) is False


def test_current_manifest_path_uses_pinned_oxipng_version(tmp_path: Path) -> None:
    (tmp_path / "Cargo.toml").write_text(
        '[dependencies]\noxi = { package = "oxipng", version = "=10.1.1" }\n',
        encoding="utf-8",
    )

    assert current_manifest_path(tmp_path) == tmp_path / "docs/api-surface/oxipng-10.1.1.toml"


CLI_RS_SAMPLE = """
pub fn build_command() -> Command {
    Command::new("oxipng")
        .arg(Arg::new("files").help("Input (use '-' for stdin)").index(1))
        .arg(
            Arg::new("optimization")
                .long_help("\\
Example: --fake-flag (not an arg) \\
    0 => --zc 5")
                .short('o')
                .long("opt")
                .value_parser(["0", "1", "max"]),
        )
        .arg(
            Arg::new("zopfli")
                .short('z')
                .short_alias('Z') // backwards compat
                .long("zopfli")
                .action(ArgAction::SetTrue),
        )
        .arg(Arg::new("compression").long("zc").value_parser(0..=12))
        .arg(Arg::new("threads").short('t').long("threads"))
        .arg(Arg::new("parallel-files").long("sequential").action(ArgAction::SetFalse))
}
"""
DISPLAY_CHUNKS_SAMPLE = 'pub const DISPLAY_CHUNKS: [[u8; 4]; 2] = [*b"cICP", *b"sRGB"];'


def test_parse_cli_rs_extracts_flags_aliases_values_and_ignores_help_prose() -> None:
    cli = parse_cli_rs(CLI_RS_SAMPLE, DISPLAY_CHUNKS_SAMPLE)

    assert cli.args["files"].positional is True
    assert cli.args["files"].takes_value is True
    assert cli.args["optimization"].flags == ("--opt", "-o")
    assert cli.args["optimization"].values == ("0", "1", "max")
    assert cli.args["zopfli"].flags == ("--zopfli", "-Z", "-z")
    assert cli.args["zopfli"].takes_value is False
    assert cli.args["compression"].value_range == "0..=12"
    assert cli.args["parallel-files"].takes_value is False
    assert cli.display_chunks == ("cICP", "sRGB")

    with pytest.raises(ValueError, match="no CLI arguments found"):
        parse_cli_rs("pub fn build_command() {}")
    with pytest.raises(ValueError, match="unbalanced parentheses"):
        parse_cli_rs('Command::new("x").arg(Arg::new("a")')


def test_compare_cli_surface_flags_new_removed_mismatched_and_allowlist_drift() -> None:
    cli = parse_cli_rs(CLI_RS_SAMPLE)
    manifest: dict[str, object] = {
        "cli": {
            "exposed": {
                "files": {"positional": True, "takes_value": True},
                "optimization": {
                    "flags": ["-o", "--opt"],
                    "takes_value": True,
                    "values": ["0", "1"],
                },
                "removed-flag": {"flags": ["--gone"], "takes_value": False},
            },
            "omitted": {
                "threads": {"flags": ["--threads"], "reason": "wrong flags"},
                "stale": {"flags": ["--stale"], "reason": "gone upstream"},
            },
            "extensions": {"seq": {"flags": ["--sequential"], "takes_value": False}},
            "absent": {"zop": {"flags": ["-z"], "reason": "appeared upstream"}},
        }
    }

    report = compare_cli_surface(cli, manifest)

    assert report["new_upstream_args"] == ["compression", "parallel-files", "zopfli"]
    assert report["removed_exposed_args"] == ["removed-flag"]
    assert any("optimization: values" in msg for msg in report["mismatched_exposed_args"])
    assert report["stale_omitted_args"] == ["stale", "threads"]
    assert report["colliding_extensions"] == ["--sequential"]
    assert report["unexpected_upstream_absent_flags"] == ["-z"]
    assert report["blocking"] is True


def test_find_upstream_crate_dir_and_cli_check_exit_codes(tmp_path: Path) -> None:
    (tmp_path / "Cargo.toml").write_text(
        '[dependencies]\noxi = { package = "oxipng", version = "=10.2.1" }\n', encoding="utf-8"
    )
    crate = tmp_path / "cargo/registry/src/index.crates.io-abc/oxipng-10.2.1"
    (crate / "src").mkdir(parents=True)
    (crate / "src/cli.rs").write_text(CLI_RS_SAMPLE, encoding="utf-8")

    assert find_upstream_crate_dir(tmp_path, cargo_home=tmp_path / "cargo") == crate
    with pytest.raises(FileNotFoundError, match=r"src/cli\.rs not found"):
        find_upstream_crate_dir(tmp_path, cargo_home=tmp_path / "empty-cargo")
    with pytest.raises(FileNotFoundError, match=r"upstream cli\.rs not found"):
        parse_upstream_cli(tmp_path / "missing")

    manifest_path = tmp_path / "manifest.toml"
    manifest_path.write_text(
        """[cli.exposed]
files = { positional = true, takes_value = true }
optimization = { flags = ["-o", "--opt"], takes_value = true, values = ["0", "1", "max"] }
zopfli = { flags = ["-z", "-Z", "--zopfli"], takes_value = false }
compression = { flags = ["--zc"], takes_value = true, value_range = "0..=12" }
parallel-files = { flags = ["--sequential"], takes_value = false }
[cli.omitted]
threads = { flags = ["-t", "--threads"], reason = "omitted" }
""",
        encoding="utf-8",
    )
    assert (
        scan_main(["--check-cli", "--upstream", str(crate), "--manifest", str(manifest_path)]) == 0
    )

    (crate / "src/cli.rs").write_text(
        CLI_RS_SAMPLE.replace(
            "}\n", '.arg(Arg::new("extra").long("extra").action(ArgAction::SetTrue))\n}\n'
        ),
        encoding="utf-8",
    )
    assert (
        scan_main(["--check-cli", "--upstream", str(crate), "--manifest", str(manifest_path)]) == 1
    )
    assert validate_local_cli(
        parse_upstream_cli(crate),
        LocalCliSurface(("files",), {}, {}, {}),
        load_manifest(manifest_path),
    )
