use super::parse::{bit_depth_from_u8, parse_bit_depth, BIT_DEPTH_ERROR};
use super::validate::bit_depth_value;
use super::PyRawImage;
use crate::python_values::{
    extract_u32_strict, is_oxipng_compat_type, py_int_attr, py_string_attr,
};
use pyo3::exceptions::{PyDeprecationWarning, PyTypeError, PyValueError};
use pyo3::ffi::c_str;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString, PyTuple};

impl PyRawImage {
    pub(super) fn new_stable(
        args: &Bound<'_, PyTuple>,
        kwargs: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<Self> {
        reject_extra_kwargs(
            kwargs,
            &[
                "width",
                "height",
                "color_type",
                "bit_depth",
                "data",
                "palette",
                "transparent",
            ],
        )?;
        let width =
            extract_u32_strict(&raw_image_required_arg(args, kwargs, 0, "width")?, "width")?;
        let height = extract_u32_strict(
            &raw_image_required_arg(args, kwargs, 1, "height")?,
            "height",
        )?;
        let color_type = raw_image_required_arg(args, kwargs, 2, "color_type")?;
        let bit_depth = raw_image_required_arg(args, kwargs, 3, "bit_depth")?;
        let data = raw_image_required_arg(args, kwargs, 4, "data")?;
        let palette = raw_image_kwarg(kwargs, "palette")?;
        let transparent = raw_image_kwarg(kwargs, "transparent")?;
        Self::from_parts(
            width,
            height,
            &color_type,
            &bit_depth,
            &data,
            palette.as_ref(),
            transparent.as_ref(),
        )
    }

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
        let (kind, palette, transparent) = if let Some(color_type) = color_type {
            let kind = py_string_attr(&color_type, "kind")?.ok_or_else(|| {
                PyValueError::new_err("color_type compatibility object missing kind")
            })?;
            let palette = color_type.getattr("palette")?;
            let transparent = color_type.getattr("transparent")?;
            (
                PyString::new(args.py(), &kind),
                (!palette.is_none()).then_some(palette),
                (!transparent.is_none()).then_some(transparent),
            )
        } else {
            (PyString::new(args.py(), "rgba"), None, None)
        };

        let bit_depth = bit_depth_value(bit_depth).into_pyobject(args.py())?;
        Self::from_parts(
            width,
            height,
            kind.as_any(),
            bit_depth.as_any(),
            &data,
            palette.as_ref(),
            transparent.as_ref(),
        )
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

fn raw_image_kwarg<'py>(
    kwargs: Option<&Bound<'py, PyDict>>,
    name: &str,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    kwargs
        .map(|dict| dict.get_item(name))
        .transpose()
        .map(Option::flatten)
}

fn raw_image_required_arg<'py>(
    args: &Bound<'py, PyTuple>,
    kwargs: Option<&Bound<'py, PyDict>>,
    index: usize,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    let keyword_value = raw_image_kwarg(kwargs, name)?;
    if index < args.len() {
        if keyword_value.is_some() {
            return Err(PyTypeError::new_err(format!(
                "RawImage got multiple values for argument '{name}'"
            )));
        }
        return args.get_item(index);
    }
    keyword_value.ok_or_else(|| {
        PyTypeError::new_err(format!(
            "RawImage missing required argument '{name}' for stable constructor"
        ))
    })
}

fn reject_extra_kwargs(kwargs: Option<&Bound<'_, PyDict>>, allowed: &[&str]) -> PyResult<()> {
    if let Some(dict) = kwargs {
        for key in dict.keys().iter() {
            let key: String = key.extract()?;
            if !allowed.contains(&key.as_str()) {
                return Err(PyTypeError::new_err(format!(
                    "unsupported RawImage option: {key}"
                )));
            }
        }
    }
    Ok(())
}
