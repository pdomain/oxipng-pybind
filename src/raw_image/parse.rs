use super::colors::{extract_u16, parse_palette, parse_rgb16_with_depth};
use super::validate::validate_transparent_value;
use crate::python_values::{reject_bool, value_as_string};
use pyo3::exceptions::{PyAttributeError, PyValueError};
use pyo3::prelude::*;

pub(super) const BIT_DEPTH_ERROR: &str = "bit_depth must be one of: 1, 2, 4, 8, 16";

pub(super) fn bit_depth_from_u8(raw_value: u8) -> PyResult<oxi::BitDepth> {
    oxi::BitDepth::try_from(raw_value).map_err(|_| PyValueError::new_err(BIT_DEPTH_ERROR))
}

pub(super) fn parse_bit_depth(value: &Bound<'_, PyAny>) -> PyResult<oxi::BitDepth> {
    let raw_value = match value.getattr("value") {
        Ok(enum_value) => enum_value.extract::<u8>(),
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => {
            reject_bool(value, "bit_depth")?;
            value.extract::<u8>()
        }
        Err(error) => return Err(error),
    }
    .map_err(|_| PyValueError::new_err(BIT_DEPTH_ERROR))?;

    bit_depth_from_u8(raw_value)
}

pub(super) fn parse_color_type(
    color_type: &Bound<'_, PyAny>,
    bit_depth: oxi::BitDepth,
    palette: Option<&Bound<'_, PyAny>>,
    transparent: Option<&Bound<'_, PyAny>>,
) -> PyResult<oxi::ColorType> {
    match value_as_string(color_type, "color_type")?.as_str() {
        "grayscale" => {
            let transparent_shade = transparent
                .map(|value| extract_u16(value, "transparent"))
                .transpose()?;
            if let Some(value) = transparent_shade {
                validate_transparent_value(value, bit_depth)?;
            }
            Ok(oxi::ColorType::Grayscale { transparent_shade })
        }
        "rgb" => {
            let transparent_color = transparent
                .map(|value| parse_rgb16_with_depth(value, "transparent", bit_depth))
                .transpose()?;
            Ok(oxi::ColorType::RGB { transparent_color })
        }
        "indexed" => {
            if transparent.is_some() {
                return Err(PyValueError::new_err(
                    "transparent is not supported for indexed raw images; use alpha values in palette entries",
                ));
            }
            Ok(oxi::ColorType::Indexed {
                palette: parse_palette(palette)?,
            })
        }
        "grayscale_alpha" => {
            if transparent.is_some() {
                return Err(PyValueError::new_err(
                    "transparent is not supported for grayscale_alpha raw images",
                ));
            }
            Ok(oxi::ColorType::GrayscaleAlpha)
        }
        "rgba" => {
            if transparent.is_some() {
                return Err(PyValueError::new_err(
                    "transparent is not supported for rgba raw images",
                ));
            }
            Ok(oxi::ColorType::RGBA)
        }
        _ => Err(PyValueError::new_err(
            "color_type must be one of: grayscale, rgb, indexed, grayscale_alpha, rgba",
        )),
    }
}
