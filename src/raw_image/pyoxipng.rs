use super::constructors::{raw_image_kwarg, reject_extra_kwargs};
use super::parse::{bit_depth_from_u8, parse_bit_depth, BIT_DEPTH_ERROR};
use super::validate::bit_depth_value;
use super::{ColorArgs, PyRawImage, RawImageParts};
use crate::python_values::{
    extract_u32_strict, is_oxipng_compat_type, py_int_attr, py_string_attr,
};
use pyo3::exceptions::{PyDeprecationWarning, PyTypeError, PyValueError};
use pyo3::ffi::c_str;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString, PyTuple};

impl PyRawImage {
    /// Build from the deprecated pyoxipng call form, `RawImage(data, width, height, ...)`.
    pub(super) fn new_pyoxipng_compat(
        args: &Bound<'_, PyTuple>,
        kwargs: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<Self> {
        warn_pyoxipng_compat(args.py())?;

        let data = args.get_item(0)?;
        let width = extract_u32_strict(&args.get_item(1)?, "width")?;
        let height = extract_u32_strict(&args.get_item(2)?, "height")?;
        let color_type = compat_color_type(kwargs)?;
        let bit_depth_arg = raw_image_kwarg(kwargs, "bit_depth")?;
        reject_extra_kwargs(kwargs, &["color_type", "bit_depth"])?;

        let bit_depth = compat_bit_depth(bit_depth_arg.as_ref(), color_type.as_ref())?;
        let color = compat_color_args(args.py(), color_type.as_ref())?;
        let bit_depth = bit_depth_value(bit_depth).into_pyobject(args.py())?;
        Self::from_parts(&RawImageParts {
            width,
            height,
            color,
            bit_depth: bit_depth.into_any(),
            data,
        })
    }
}

fn warn_pyoxipng_compat(py: Python<'_>) -> PyResult<()> {
    PyErr::warn(
        py,
        &py.get_type::<PyDeprecationWarning>(),
        c_str!(
            "pyoxipng compatibility path is unsupported; migrate to oxipng-pybind's stable API; this compatibility path will be removed in a future release."
        ),
        2,
    )
}

fn compat_color_type<'py>(
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let color_type = raw_image_kwarg(kwargs, "color_type")?;
    if let Some(color_type) = &color_type {
        if !is_oxipng_compat_type(color_type, "_CompatColorType")? {
            return Err(PyTypeError::new_err(
                "color_type must be created by ColorType compatibility factories",
            ));
        }
    }
    Ok(color_type)
}

/// Without a `color_type`, the compatibility constructor defaults to RGBA.
fn compat_color_args<'py>(
    py: Python<'py>,
    color_type: Option<&Bound<'py, PyAny>>,
) -> PyResult<ColorArgs<'py>> {
    let Some(color_type) = color_type else {
        return Ok(ColorArgs {
            color_type: PyString::new(py, "rgba").into_any(),
            palette: None,
            transparent: None,
        });
    };
    let kind = py_string_attr(color_type, "kind")?
        .ok_or_else(|| PyValueError::new_err("color_type compatibility object missing kind"))?;
    let palette = color_type.getattr("palette")?;
    let transparent = color_type.getattr("transparent")?;
    Ok(ColorArgs {
        color_type: PyString::new(py, &kind).into_any(),
        palette: (!palette.is_none()).then_some(palette),
        transparent: (!transparent.is_none()).then_some(transparent),
    })
}

/// An explicit `bit_depth` wins over the one carried by `color_type`.
fn compat_bit_depth(
    bit_depth: Option<&Bound<'_, PyAny>>,
    color_type: Option<&Bound<'_, PyAny>>,
) -> PyResult<oxi::BitDepth> {
    if let Some(bit_depth) = bit_depth {
        return parse_bit_depth(bit_depth);
    }
    let Some(color_type) = color_type else {
        return Ok(oxi::BitDepth::Eight);
    };
    let raw_bit_depth = py_int_attr(color_type, "bit_depth")?.ok_or_else(|| {
        PyValueError::new_err("color_type compatibility object missing bit_depth")
    })?;
    let raw_bit_depth =
        u8::try_from(raw_bit_depth).map_err(|_| PyValueError::new_err(BIT_DEPTH_ERROR))?;
    bit_depth_from_u8(raw_bit_depth)
}
