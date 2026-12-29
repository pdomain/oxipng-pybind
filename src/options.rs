mod apply;
mod codec;
mod filters;
mod values;

use apply::{apply_advanced_option, apply_core_option, apply_limit_option, apply_nullable_option};
use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use values::{parse_bool, parse_level};

#[derive(Clone, Copy)]
pub(crate) enum ParseMode {
    File,
    Memory,
}

pub(crate) struct ParsedOptions {
    pub(crate) options: oxi::Options,
    pub(crate) backup: bool,
    pub(crate) preserve_attrs: bool,
}

const DEFAULT_LEVEL: u8 = 2;

pub(crate) fn parse_options(
    kwargs: Option<&Bound<'_, PyDict>>,
    mode: ParseMode,
) -> PyResult<ParsedOptions> {
    // The preset must exist before other options override it. An invalid level
    // falls back here and is reported by `apply_option`, so errors still come
    // out in keyword order.
    let level = match kwargs {
        Some(dict) => dict
            .get_item("level")?
            .and_then(|value| parse_level(&value).ok())
            .unwrap_or(DEFAULT_LEVEL),
        None => DEFAULT_LEVEL,
    };
    let mut parsed = ParsedOptions {
        options: oxi::Options::from_preset(level),
        backup: false,
        preserve_attrs: false,
    };

    if let Some(dict) = kwargs {
        for (key, value) in dict.iter() {
            let key: String = key.extract()?;
            apply_option(&mut parsed, &key, &value, mode)?;
        }
    }
    Ok(parsed)
}

/// Applies one keyword argument on top of the preset in `parsed`.
///
/// Presets set only `deflater`, `filters` and `fast_evaluation`, so the
/// deflate override still starts from the preset's deflater.
fn apply_option(
    parsed: &mut ParsedOptions,
    key: &str,
    value: &Bound<'_, PyAny>,
    mode: ParseMode,
) -> PyResult<()> {
    let handled = apply_core_option(&mut parsed.options, key, value)?
        || apply_nullable_option(&mut parsed.options, key, value)?
        || apply_file_option(parsed, key, value, mode)?
        || apply_advanced_option(&mut parsed.options, key, value)?
        || apply_limit_option(&mut parsed.options, key, value)?;
    if handled {
        Ok(())
    } else {
        // Also covers `backup` and `preserve_attrs` outside file mode.
        Err(PyTypeError::new_err(format!("unsupported option: {key}")))
    }
}

/// Apply `backup` or `preserve_attrs`, which only file mode accepts.
/// Returns `false` for any other key or outside file mode.
fn apply_file_option(
    parsed: &mut ParsedOptions,
    key: &str,
    value: &Bound<'_, PyAny>,
    mode: ParseMode,
) -> PyResult<bool> {
    if !matches!(mode, ParseMode::File) {
        return Ok(false);
    }
    match key {
        "backup" => parsed.backup = parse_bool(value, key)?,
        "preserve_attrs" => parsed.preserve_attrs = parse_bool(value, key)?,
        _ => return Ok(false),
    }
    Ok(true)
}
