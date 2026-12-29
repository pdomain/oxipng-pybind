use crate::python_values::{is_oxipng_compat_type, py_int_attr, py_string_attr, value_as_string};
use indexmap::IndexSet;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use std::num::NonZeroU64;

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

pub(super) fn parse_strip(value: &Bound<'_, PyAny>) -> PyResult<oxi::StripChunks> {
    if is_oxipng_compat_type(value, "_CompatStripChunks")? {
        return parse_compat_strip(value);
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

fn parse_compat_strip(value: &Bound<'_, PyAny>) -> PyResult<oxi::StripChunks> {
    let mode = py_string_attr(value, "mode")?
        .ok_or_else(|| PyValueError::new_err("strip compatibility object missing mode"))?;
    let names = value
        .getattr("names")?
        .cast_into::<PyTuple>()
        .map_err(|_| PyValueError::new_err("strip compatibility object names must be a tuple"))?;
    let mut parsed = IndexSet::new();
    for item in names.iter() {
        let name: String = item.extract()?;
        parsed.insert(parse_chunk_name_text(&name)?);
    }
    match mode.as_str() {
        "strip" => Ok(oxi::StripChunks::Strip(parsed)),
        "keep" => Ok(oxi::StripChunks::Keep(parsed)),
        "none" => Ok(oxi::StripChunks::None),
        "safe" => Ok(oxi::StripChunks::Safe),
        "all" => Ok(oxi::StripChunks::All),
        _ => Err(PyValueError::new_err(
            "strip compatibility mode must be strip, keep, none, safe, or all",
        )),
    }
}

pub(super) fn parse_deflater(
    value: &Bound<'_, PyAny>,
    preset_deflater: oxi::Deflater,
) -> PyResult<oxi::Deflater> {
    if is_oxipng_compat_type(value, "_CompatDeflater")? {
        return parse_compat_deflater(value);
    }

    match value_as_string(value, "deflate")?.as_str() {
        "libdeflater" => Ok(preset_deflater),
        "zopfli" => Ok(oxi::Deflater::Zopfli(oxi::ZopfliOptions::default())),
        _ => Err(PyValueError::new_err(
            "deflate must be one of: libdeflater, zopfli",
        )),
    }
}

fn parse_compat_deflater(value: &Bound<'_, PyAny>) -> PyResult<oxi::Deflater> {
    let kind = py_string_attr(value, "kind")?
        .ok_or_else(|| PyValueError::new_err("deflate compatibility object missing kind"))?;
    let raw_value = py_int_attr(value, "value")?
        .ok_or_else(|| PyValueError::new_err("deflate compatibility object missing value"))?;
    match kind.as_str() {
        "libdeflater" => {
            let compression = u8::try_from(raw_value)
                .ok()
                .filter(|compression| *compression <= 12)
                .ok_or_else(|| {
                    PyValueError::new_err("deflate libdeflater compression must be 0-12")
                })?;
            Ok(oxi::Deflater::Libdeflater { compression })
        }
        "zopfli" => {
            let iterations = u8::try_from(raw_value)
                .ok()
                .map(u64::from)
                .and_then(NonZeroU64::new)
                .ok_or_else(|| PyValueError::new_err("deflate zopfli iterations must be 1-255"))?;
            Ok(oxi::Deflater::Zopfli(oxi::ZopfliOptions {
                iteration_count: iterations,
                ..Default::default()
            }))
        }
        _ => Err(PyValueError::new_err(
            "deflate compatibility kind must be libdeflater or zopfli",
        )),
    }
}
