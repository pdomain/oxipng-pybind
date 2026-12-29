use super::validate::validate_transparent_value;
use crate::python_values::reject_bool;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyTuple};

fn extract_narrow<T: TryFrom<u32>>(
    value: &Bound<'_, PyAny>,
    context: &str,
    type_name: &str,
) -> PyResult<T> {
    reject_bool(value, context)?;
    let parsed: u32 = value
        .extract()
        .map_err(|_| PyValueError::new_err(format!("{context} must contain integers")))?;
    T::try_from(parsed)
        .map_err(|_| PyValueError::new_err(format!("{context} values must fit in {type_name}")))
}

pub(super) fn extract_u16(value: &Bound<'_, PyAny>, context: &str) -> PyResult<u16> {
    extract_narrow(value, context, "u16")
}

fn extract_u8(value: &Bound<'_, PyAny>, context: &str) -> PyResult<u8> {
    extract_narrow(value, context, "u8")
}

pub(super) fn parse_rgb16_with_depth(
    value: &Bound<'_, PyAny>,
    context: &str,
    bit_depth: oxi::BitDepth,
) -> PyResult<oxi::RGB16> {
    let tuple = value
        .cast::<PyTuple>()
        .map_err(|_| PyValueError::new_err(format!("{context} must be a 3-tuple")))?;
    if tuple.len() != 3 {
        return Err(PyValueError::new_err(format!(
            "{context} must be a 3-tuple"
        )));
    }
    let r = extract_u16(&tuple.get_item(0)?, context)?;
    let g = extract_u16(&tuple.get_item(1)?, context)?;
    let b = extract_u16(&tuple.get_item(2)?, context)?;
    validate_transparent_value(r, bit_depth)?;
    validate_transparent_value(g, bit_depth)?;
    validate_transparent_value(b, bit_depth)?;
    Ok(oxi::RGB16::new(r, g, b))
}

fn parse_palette_color(value: &Bound<'_, PyAny>) -> PyResult<oxi::RGBA8> {
    let tuple = value
        .cast::<PyTuple>()
        .map_err(|_| PyValueError::new_err("palette entries must be 3- or 4-tuples"))?;
    if tuple.len() != 3 && tuple.len() != 4 {
        return Err(PyValueError::new_err(
            "palette entries must be 3- or 4-tuples",
        ));
    }
    let alpha = if tuple.len() == 4 {
        extract_u8(&tuple.get_item(3)?, "palette")?
    } else {
        255
    };
    Ok(oxi::RGBA8::new(
        extract_u8(&tuple.get_item(0)?, "palette")?,
        extract_u8(&tuple.get_item(1)?, "palette")?,
        extract_u8(&tuple.get_item(2)?, "palette")?,
        alpha,
    ))
}

pub(super) fn parse_palette(value: Option<&Bound<'_, PyAny>>) -> PyResult<Vec<oxi::RGBA8>> {
    let Some(value) = value else {
        return Err(PyValueError::new_err(
            "palette is required for indexed raw images",
        ));
    };
    let list = value
        .cast::<PyList>()
        .map_err(|_| PyValueError::new_err("palette must be a list of colors"))?;
    if list.is_empty() || list.len() > 256 {
        return Err(PyValueError::new_err(
            "palette must contain between 1 and 256 colors",
        ));
    }
    list.iter().map(|item| parse_palette_color(&item)).collect()
}
