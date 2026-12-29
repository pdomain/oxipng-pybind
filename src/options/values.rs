use crate::python_values::{is_bool, reject_bool, value_as_string};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use std::time::Duration;

const TIMEOUT_ERROR: &str = "timeout must be a non-negative number of seconds or None";
const MAX_SIZE_ERROR: &str = "max_decompressed_size must be a non-negative integer or None";

pub(super) fn parse_bool(value: &Bound<'_, PyAny>, option: &str) -> PyResult<bool> {
    if !is_bool(value) {
        return Err(PyTypeError::new_err(format!("{option} must be a bool")));
    }
    value.extract()
}

pub(super) fn parse_advanced_bool(
    value: &Bound<'_, PyAny>,
    option: &str,
) -> PyResult<Option<bool>> {
    if value.is_none() {
        return Ok(None);
    }
    parse_bool(value, option).map(Some)
}

pub(super) fn parse_timeout(value: &Bound<'_, PyAny>) -> PyResult<Option<Duration>> {
    if value.is_none() {
        return Ok(None);
    }

    if is_bool(value) {
        return Err(PyTypeError::new_err(TIMEOUT_ERROR));
    }

    let seconds: f64 = value
        .extract()
        .map_err(|_| PyTypeError::new_err(TIMEOUT_ERROR))?;
    if !seconds.is_finite() || seconds < 0.0 {
        return Err(PyValueError::new_err(TIMEOUT_ERROR));
    }

    Duration::try_from_secs_f64(seconds)
        .map(Some)
        .map_err(|_| PyValueError::new_err(TIMEOUT_ERROR))
}

pub(super) fn parse_max_decompressed_size(value: &Bound<'_, PyAny>) -> PyResult<Option<usize>> {
    if value.is_none() {
        return Ok(None);
    }

    if is_bool(value) {
        return Err(PyTypeError::new_err(MAX_SIZE_ERROR));
    }

    let parsed: i128 = value
        .extract()
        .map_err(|_| PyTypeError::new_err(MAX_SIZE_ERROR))?;
    if parsed < 0 {
        return Err(PyValueError::new_err(MAX_SIZE_ERROR));
    }

    usize::try_from(parsed)
        .map(Some)
        .map_err(|_| PyValueError::new_err(MAX_SIZE_ERROR))
}

pub(super) fn parse_level(value: &Bound<'_, PyAny>) -> PyResult<u8> {
    reject_bool(value, "level")?;
    let parsed: i64 = value
        .extract()
        .map_err(|_| PyValueError::new_err("level must be an integer from 0 to 6"))?;

    u8::try_from(parsed)
        .ok()
        .filter(|level| *level <= 6)
        .ok_or_else(|| PyValueError::new_err("level must be between 0 and 6 inclusive"))
}

pub(super) fn parse_interlace(value: &Bound<'_, PyAny>) -> PyResult<Option<bool>> {
    match value_as_string(value, "interlace")?.as_str() {
        "keep" => Ok(None),
        "off" | "0" => Ok(Some(false)),
        "on" | "1" => Ok(Some(true)),
        _ => Err(PyValueError::new_err(
            "interlace must be one of: keep, off, on, 0, 1",
        )),
    }
}
