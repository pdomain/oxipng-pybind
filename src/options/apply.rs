use super::codec::{parse_deflater, parse_strip};
use super::filters::parse_filters;
use super::values::{
    parse_advanced_bool, parse_bool, parse_interlace, parse_level, parse_max_decompressed_size,
    parse_timeout,
};
use pyo3::prelude::*;

/// Apply `level`, `fix_errors` or `force`. Returns `false` for any other key.
pub(super) fn apply_core_option(
    options: &mut oxi::Options,
    key: &str,
    value: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    match key {
        "level" => {
            parse_level(value)?;
        }
        "fix_errors" => options.fix_errors = parse_bool(value, key)?,
        "force" => options.force = parse_bool(value, key)?,
        _ => return Ok(false),
    }
    Ok(true)
}

/// Apply an option where `None` keeps the current setting: `interlace`,
/// `strip`, `deflate` or `filter`. Returns `false` for any other key.
pub(super) fn apply_nullable_option(
    options: &mut oxi::Options,
    key: &str,
    value: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let current_deflater = options.deflater;
    match key {
        "interlace" => set_unless_none(&mut options.interlace, value, parse_interlace)?,
        "strip" => set_unless_none(&mut options.strip, value, parse_strip)?,
        "deflate" => set_unless_none(&mut options.deflater, value, |value| {
            parse_deflater(value, current_deflater)
        })?,
        "filter" => set_unless_none(&mut options.filters, value, parse_filters)?,
        _ => return Ok(false),
    }
    Ok(true)
}

fn set_unless_none<T>(
    target: &mut T,
    value: &Bound<'_, PyAny>,
    parse: impl FnOnce(&Bound<'_, PyAny>) -> PyResult<T>,
) -> PyResult<()> {
    if !value.is_none() {
        *target = parse(value)?;
    }
    Ok(())
}

/// Apply an advanced boolean option. Returns `false` for any other key.
pub(super) fn apply_advanced_option(
    options: &mut oxi::Options,
    key: &str,
    value: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let Some(target) = advanced_bool_field(options, key) else {
        return Ok(false);
    };
    set_if_some(target, parse_advanced_bool(value, key)?);
    Ok(true)
}

fn advanced_bool_field<'a>(options: &'a mut oxi::Options, key: &str) -> Option<&'a mut bool> {
    match key {
        "optimize_alpha" => Some(&mut options.optimize_alpha),
        "bit_depth_reduction" => Some(&mut options.bit_depth_reduction),
        "color_type_reduction" => Some(&mut options.color_type_reduction),
        "palette_reduction" => Some(&mut options.palette_reduction),
        "grayscale_reduction" => Some(&mut options.grayscale_reduction),
        "idat_recoding" => Some(&mut options.idat_recoding),
        "scale_16" => Some(&mut options.scale_16),
        "fast_evaluation" => Some(&mut options.fast_evaluation),
        _ => None,
    }
}

/// Apply `timeout` or `max_decompressed_size`. Returns `false` for any other key.
pub(super) fn apply_limit_option(
    options: &mut oxi::Options,
    key: &str,
    value: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    match key {
        "timeout" => options.timeout = parse_timeout(value)?,
        "max_decompressed_size" => {
            if let Some(size) = parse_max_decompressed_size(value)? {
                options.max_decompressed_size = Some(size);
            }
        }
        _ => return Ok(false),
    }
    Ok(true)
}

fn set_if_some(target: &mut bool, value: Option<bool>) {
    if let Some(value) = value {
        *target = value;
    }
}
