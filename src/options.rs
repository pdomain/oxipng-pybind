use crate::python_values::{
    is_bool, is_oxipng_compat_type, py_int_attr, py_string_attr, reject_bool, value_as_string,
};
use indexmap::IndexSet;
use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet, PyString, PyTuple};
use std::num::NonZeroU64;
use std::time::Duration;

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

fn enum_value_is_present(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    match value.getattr("value") {
        Ok(_) => Ok(true),
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => Ok(false),
        Err(error) => Err(error),
    }
}

fn parse_bool(value: &Bound<'_, PyAny>, option: &str) -> PyResult<bool> {
    if !is_bool(value) {
        return Err(PyTypeError::new_err(format!("{option} must be a bool")));
    }
    value.extract()
}

fn parse_advanced_bool(value: &Bound<'_, PyAny>, option: &str) -> PyResult<Option<bool>> {
    if value.is_none() {
        return Ok(None);
    }
    parse_bool(value, option).map(Some)
}

fn parse_timeout(value: &Bound<'_, PyAny>) -> PyResult<Option<Duration>> {
    if value.is_none() {
        return Ok(None);
    }

    if is_bool(value) {
        return Err(PyTypeError::new_err(
            "timeout must be a non-negative number of seconds or None",
        ));
    }

    let seconds: f64 = value.extract().map_err(|_| {
        PyTypeError::new_err("timeout must be a non-negative number of seconds or None")
    })?;
    if !seconds.is_finite() || seconds < 0.0 {
        return Err(PyValueError::new_err(
            "timeout must be a non-negative number of seconds or None",
        ));
    }

    Duration::try_from_secs_f64(seconds).map(Some).map_err(|_| {
        PyValueError::new_err("timeout must be a non-negative number of seconds or None")
    })
}

fn parse_max_decompressed_size(value: &Bound<'_, PyAny>) -> PyResult<Option<usize>> {
    if value.is_none() {
        return Ok(None);
    }

    if is_bool(value) {
        return Err(PyTypeError::new_err(
            "max_decompressed_size must be a non-negative integer or None",
        ));
    }

    let parsed: i128 = value.extract().map_err(|_| {
        PyTypeError::new_err("max_decompressed_size must be a non-negative integer or None")
    })?;
    if parsed < 0 {
        return Err(PyValueError::new_err(
            "max_decompressed_size must be a non-negative integer or None",
        ));
    }

    usize::try_from(parsed).map(Some).map_err(|_| {
        PyValueError::new_err("max_decompressed_size must be a non-negative integer or None")
    })
}

fn parse_level(value: &Bound<'_, PyAny>) -> PyResult<u8> {
    reject_bool(value, "level")?;
    let parsed: i64 = value
        .extract()
        .map_err(|_| PyValueError::new_err("level must be an integer from 0 to 6"))?;

    u8::try_from(parsed)
        .ok()
        .filter(|level| *level <= 6)
        .ok_or_else(|| PyValueError::new_err("level must be between 0 and 6 inclusive"))
}

fn parse_interlace(value: &Bound<'_, PyAny>) -> PyResult<Option<bool>> {
    match value_as_string(value, "interlace")?.as_str() {
        "keep" => Ok(None),
        "off" | "0" => Ok(Some(false)),
        "on" | "1" => Ok(Some(true)),
        _ => Err(PyValueError::new_err(
            "interlace must be one of: keep, off, on, 0, 1",
        )),
    }
}

fn parse_chunk_name_text(name: &str) -> PyResult<[u8; 4]> {
    let bytes = name.as_bytes();
    let name: [u8; 4] = bytes
        .try_into()
        .map_err(|_| PyValueError::new_err("chunk name must be exactly 4 ASCII letters"))?;
    if !name.iter().all(u8::is_ascii_alphabetic) {
        return Err(PyValueError::new_err(
            "chunk name must be exactly 4 ASCII letters",
        ));
    }
    Ok(name)
}

fn parse_strip(value: &Bound<'_, PyAny>) -> PyResult<oxi::StripChunks> {
    if is_oxipng_compat_type(value, "_CompatStripChunks")? {
        let mode = py_string_attr(value, "mode")?
            .ok_or_else(|| PyValueError::new_err("strip compatibility object missing mode"))?;
        let names = value
            .getattr("names")?
            .cast_into::<PyTuple>()
            .map_err(|_| {
                PyValueError::new_err("strip compatibility object names must be a tuple")
            })?;
        let mut parsed = IndexSet::new();
        for item in names.iter() {
            let name: String = item.extract()?;
            parsed.insert(parse_chunk_name_text(&name)?);
        }
        return match mode.as_str() {
            "strip" => Ok(oxi::StripChunks::Strip(parsed)),
            "keep" => Ok(oxi::StripChunks::Keep(parsed)),
            "none" => Ok(oxi::StripChunks::None),
            "safe" => Ok(oxi::StripChunks::Safe),
            "all" => Ok(oxi::StripChunks::All),
            _ => Err(PyValueError::new_err(
                "strip compatibility mode must be strip, keep, none, safe, or all",
            )),
        };
    }

    match value_as_string(value, "strip")?.as_str() {
        "none" => Ok(oxi::StripChunks::None),
        "safe" => Ok(oxi::StripChunks::Safe),
        "all" => Ok(oxi::StripChunks::All),
        _ => Err(PyValueError::new_err(
            "strip must be one of: none, safe, all",
        )),
    }
}

fn parse_deflater(
    value: &Bound<'_, PyAny>,
    preset_deflater: oxi::Deflater,
) -> PyResult<oxi::Deflater> {
    if is_oxipng_compat_type(value, "_CompatDeflater")? {
        let kind = py_string_attr(value, "kind")?
            .ok_or_else(|| PyValueError::new_err("deflate compatibility object missing kind"))?;
        let raw_value = py_int_attr(value, "value")?
            .ok_or_else(|| PyValueError::new_err("deflate compatibility object missing value"))?;
        return match kind.as_str() {
            "libdeflater" => {
                let compression = u8::try_from(raw_value).map_err(|_| {
                    PyValueError::new_err("deflate libdeflater compression must be 0-12")
                })?;
                if compression > 12 {
                    return Err(PyValueError::new_err(
                        "deflate libdeflater compression must be 0-12",
                    ));
                }
                Ok(oxi::Deflater::Libdeflater { compression })
            }
            "zopfli" => {
                let iterations = u8::try_from(raw_value)
                    .ok()
                    .map(u64::from)
                    .and_then(NonZeroU64::new)
                    .ok_or_else(|| {
                        PyValueError::new_err("deflate zopfli iterations must be 1-255")
                    })?;
                Ok(oxi::Deflater::Zopfli(oxi::ZopfliOptions {
                    iteration_count: iterations,
                    ..Default::default()
                }))
            }
            _ => Err(PyValueError::new_err(
                "deflate compatibility kind must be libdeflater or zopfli",
            )),
        };
    }

    match value_as_string(value, "deflate")?.as_str() {
        "libdeflater" => Ok(preset_deflater),
        "zopfli" => Ok(oxi::Deflater::Zopfli(oxi::ZopfliOptions::default())),
        _ => Err(PyValueError::new_err(
            "deflate must be one of: libdeflater, zopfli",
        )),
    }
}

fn parse_filter_strategy(value: &Bound<'_, PyAny>) -> PyResult<oxi::FilterStrategy> {
    match value_as_string(value, "filter")?.as_str() {
        "none" | "0" => Ok(oxi::FilterStrategy::NONE),
        "sub" | "1" => Ok(oxi::FilterStrategy::SUB),
        "up" | "2" => Ok(oxi::FilterStrategy::UP),
        "average" | "3" => Ok(oxi::FilterStrategy::AVERAGE),
        "paeth" | "4" => Ok(oxi::FilterStrategy::PAETH),
        "minsum" | "5" => Ok(oxi::FilterStrategy::MinSum),
        "entropy" | "6" => Ok(oxi::FilterStrategy::Entropy),
        "bigrams" | "7" => Ok(oxi::FilterStrategy::Bigrams),
        "bigent" | "8" => Ok(oxi::FilterStrategy::BigEnt),
        "brute" | "9" => Ok(oxi::FilterStrategy::Brute {
            num_lines: 3,
            level: 1,
        }),
        _ => Err(PyValueError::new_err(
            "filter must be one of: none, sub, up, average, paeth, minsum, entropy, bigrams, bigent, brute, 0-9",
        )),
    }
}

fn parse_basic_row_filter(value: &str) -> PyResult<oxi::RowFilter> {
    match value {
        "none" | "0" => Ok(oxi::RowFilter::None),
        "sub" | "1" => Ok(oxi::RowFilter::Sub),
        "up" | "2" => Ok(oxi::RowFilter::Up),
        "average" | "3" => Ok(oxi::RowFilter::Average),
        "paeth" | "4" => Ok(oxi::RowFilter::Paeth),
        _ => Err(PyValueError::new_err(
            "predefined filter entries must be one of: none, sub, up, average, paeth, 0-4",
        )),
    }
}

fn parse_predefined_filters(value: &Bound<'_, PyAny>) -> PyResult<oxi::FilterStrategy> {
    let filters = value
        .getattr("filters")?
        .cast_into::<PyTuple>()
        .map_err(|_| PyValueError::new_err("predefined filter entries must be a tuple"))?;
    if filters.is_empty() {
        return Err(PyValueError::new_err("predefined filter must not be empty"));
    }

    let mut parsed = Vec::with_capacity(filters.len());
    for item in filters.iter() {
        let filter: String = item.extract()?;
        parsed.push(parse_basic_row_filter(&filter)?);
    }
    Ok(oxi::FilterStrategy::Predefined(parsed))
}

fn parse_filters(value: &Bound<'_, PyAny>) -> PyResult<IndexSet<oxi::FilterStrategy>> {
    let mut filters = IndexSet::new();

    if is_oxipng_compat_type(value, "_PredefinedFilters")? {
        filters.insert(parse_predefined_filters(value)?);
        return Ok(filters);
    }

    if value.cast::<PyString>().is_ok() || enum_value_is_present(value)? {
        filters.insert(parse_filter_strategy(value)?);
        return Ok(filters);
    }

    if let Ok(list) = value.cast::<PyList>() {
        if list.is_empty() {
            return Err(PyValueError::new_err("filter must not be empty"));
        }
        for item in list.iter() {
            filters.insert(parse_filter_strategy(&item)?);
        }
        return Ok(filters);
    }

    if let Ok(tuple) = value.cast::<PyTuple>() {
        if tuple.is_empty() {
            return Err(PyValueError::new_err("filter must not be empty"));
        }
        for item in tuple.iter() {
            filters.insert(parse_filter_strategy(&item)?);
        }
        return Ok(filters);
    }

    if let Ok(set) = value.cast::<PySet>() {
        if set.is_empty() {
            return Err(PyValueError::new_err("filter must not be empty"));
        }
        for item in set.iter() {
            filters.insert(parse_filter_strategy(&item)?);
        }
        return Ok(filters);
    }

    Err(PyValueError::new_err(
        "filter must be a string, enum value, or non-empty sequence",
    ))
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

/// Apply `level`, `fix_errors` or `force`. Returns `false` for any other key.
fn apply_core_option(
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
fn apply_nullable_option(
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

/// Apply an advanced boolean option. Returns `false` for any other key.
fn apply_advanced_option(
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
fn apply_limit_option(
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
