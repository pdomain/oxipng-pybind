use super::{ColorArgs, PyRawImage, RawImageParts};
use crate::python_values::extract_u32_strict;
use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};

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
        Self::from_parts(&RawImageParts {
            width,
            height,
            color: ColorArgs {
                color_type,
                palette,
                transparent,
            },
            bit_depth,
            data,
        })
    }
}

pub(super) fn raw_image_kwarg<'py>(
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

pub(super) fn reject_extra_kwargs(
    kwargs: Option<&Bound<'_, PyDict>>,
    allowed: &[&str],
) -> PyResult<()> {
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
