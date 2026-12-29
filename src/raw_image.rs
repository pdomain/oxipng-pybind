mod colors;
mod constructors;
mod parse;
mod pyoxipng;
mod validate;

use crate::errors::map_png_error;
use crate::options::{parse_options, ParseMode};
use crate::python_values::{bytes_like_to_vec, is_bytes_like};
use parse::{parse_bit_depth, parse_color_type};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};
use validate::{
    validate_indexed_pixels, validate_png_chunk_name, validate_raw_dimensions,
    validate_raw_image_data_length,
};

/// Raw image data for creating optimized PNG bytes.
#[pyclass(name = "RawImage")]
pub(crate) struct PyRawImage {
    inner: oxi::RawImage,
}

/// Constructor arguments that both `RawImage` call forms reduce to.
struct RawImageParts<'py> {
    width: u32,
    height: u32,
    color: ColorArgs<'py>,
    bit_depth: Bound<'py, PyAny>,
    data: Bound<'py, PyAny>,
}

/// Color type arguments, before validation against the bit depth.
struct ColorArgs<'py> {
    color_type: Bound<'py, PyAny>,
    palette: Option<Bound<'py, PyAny>>,
    transparent: Option<Bound<'py, PyAny>>,
}

impl PyRawImage {
    fn from_parts(parts: &RawImageParts<'_>) -> PyResult<Self> {
        let &RawImageParts { width, height, .. } = parts;
        let color = &parts.color;
        let bit_depth = parse_bit_depth(&parts.bit_depth)?;
        let color_type = parse_color_type(
            &color.color_type,
            bit_depth,
            color.palette.as_ref(),
            color.transparent.as_ref(),
        )?;
        validate_raw_dimensions(width, height)?;
        let data = bytes_like_to_vec(&parts.data)?;
        validate_raw_image_data_length(width, height, &color_type, bit_depth)?;
        if let oxi::ColorType::Indexed { palette } = &color_type {
            validate_indexed_pixels(&data, width, height, palette.len(), bit_depth)?;
        }
        let inner = oxi::RawImage::new(width, height, color_type, bit_depth, data)
            .map_err(map_png_error)?;
        Ok(Self { inner })
    }
}

#[pymethods]
impl PyRawImage {
    #[new]
    #[pyo3(signature = (*args, **kwargs))]
    fn new(args: &Bound<'_, PyTuple>, kwargs: Option<&Bound<'_, PyDict>>) -> PyResult<Self> {
        if args.len() == 3 {
            if is_bytes_like(&args.get_item(0)?) {
                return Self::new_pyoxipng_compat(args, kwargs);
            }
            return Self::new_stable(args, kwargs);
        }
        if args.len() <= 5 {
            return Self::new_stable(args, kwargs);
        }

        Err(PyTypeError::new_err(
            "RawImage expects either (width, height, color_type, bit_depth, data) or (data, width, height, *, color_type=..., bit_depth=...)",
        ))
    }

    /// Add an auxiliary PNG chunk.
    fn add_png_chunk(&mut self, name: &Bound<'_, PyAny>, data: &Bound<'_, PyAny>) -> PyResult<()> {
        let name = bytes_like_to_vec(name)?;
        let data = bytes_like_to_vec(data)?;
        let name: [u8; 4] = name
            .try_into()
            .map_err(|_| PyValueError::new_err("chunk name must be exactly 4 bytes"))?;
        let name = validate_png_chunk_name(name)?;
        self.inner.add_png_chunk(name, data);
        Ok(())
    }

    /// Add an ICC profile.
    fn add_icc_profile(&mut self, data: &Bound<'_, PyAny>) -> PyResult<()> {
        let data = bytes_like_to_vec(data)?;
        self.inner.add_icc_profile(&data);
        Ok(())
    }

    /// Return optimized PNG bytes.
    #[pyo3(signature = (**kwargs))]
    #[pyo3(
        text_signature = "(*, level=2, interlace=None, strip=None, deflate=None, filter=None, fix_errors=False, force=False, optimize_alpha=None, bit_depth_reduction=None, color_type_reduction=None, palette_reduction=None, grayscale_reduction=None, idat_recoding=None, scale_16=None, fast_evaluation=None, timeout=None, max_decompressed_size=None)"
    )]
    fn create_optimized_png(
        &self,
        py: Python<'_>,
        kwargs: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<Vec<u8>> {
        let parsed = parse_options(kwargs, ParseMode::Memory)?;
        py.detach(|| self.inner.create_optimized_png(&parsed.options))
            .map_err(map_png_error)
    }
}
