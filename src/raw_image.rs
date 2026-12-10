use crate::errors::map_png_error;
use crate::options::{parse_options, ParseMode};
use crate::python_values::{
    bytes_like_to_vec, extract_u32_strict, is_bytes_like, is_oxipng_compat_type, py_int_attr,
    py_string_attr, reject_bool, value_as_string,
};
use pyo3::exceptions::{PyAttributeError, PyDeprecationWarning, PyTypeError, PyValueError};
use pyo3::ffi::c_str;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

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

fn parse_bit_depth(value: &Bound<'_, PyAny>) -> PyResult<oxi::BitDepth> {
    let raw_value = match value.getattr("value") {
        Ok(enum_value) => enum_value.extract::<u8>(),
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => {
            reject_bool(value, "bit_depth")?;
            value.extract::<u8>()
        }
        Err(error) => return Err(error),
    }
    .map_err(|_| PyValueError::new_err("bit_depth must be one of: 1, 2, 4, 8, 16"))?;

    oxi::BitDepth::try_from(raw_value)
        .map_err(|_| PyValueError::new_err("bit_depth must be one of: 1, 2, 4, 8, 16"))
}

fn extract_u16(value: &Bound<'_, PyAny>, context: &str) -> PyResult<u16> {
    reject_bool(value, context)?;
    let parsed: u32 = value
        .extract()
        .map_err(|_| PyValueError::new_err(format!("{context} must contain integers")))?;
    u16::try_from(parsed)
        .map_err(|_| PyValueError::new_err(format!("{context} values must fit in u16")))
}

fn extract_u8(value: &Bound<'_, PyAny>, context: &str) -> PyResult<u8> {
    reject_bool(value, context)?;
    let parsed: u32 = value
        .extract()
        .map_err(|_| PyValueError::new_err(format!("{context} must contain integers")))?;
    u8::try_from(parsed)
        .map_err(|_| PyValueError::new_err(format!("{context} values must fit in u8")))
}

fn bit_depth_value(bit_depth: oxi::BitDepth) -> u8 {
    bit_depth as u8
}

fn max_sample_value(bit_depth: oxi::BitDepth) -> u16 {
    match bit_depth_value(bit_depth) {
        16 => u16::MAX,
        value => (1_u16 << value) - 1,
    }
}

fn validate_transparent_value(value: u16, bit_depth: oxi::BitDepth) -> PyResult<()> {
    let max = max_sample_value(bit_depth);
    if value > max {
        return Err(PyValueError::new_err(format!(
            "transparent values must be between 0 and {max} for this bit depth"
        )));
    }
    Ok(())
}

fn parse_rgb16_with_depth(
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

fn validate_png_chunk_name(name: [u8; 4]) -> PyResult<[u8; 4]> {
    if !name.iter().all(u8::is_ascii_alphabetic) {
        return Err(PyValueError::new_err(
            "chunk name must contain exactly 4 ASCII letters",
        ));
    }
    if !name[0].is_ascii_lowercase() {
        return Err(PyValueError::new_err(
            "chunk name must be an ancillary PNG chunk",
        ));
    }
    if !name[1].is_ascii_uppercase() {
        return Err(PyValueError::new_err(
            "chunk name must be a public PNG chunk",
        ));
    }
    if !name[2].is_ascii_uppercase() {
        return Err(PyValueError::new_err(
            "chunk name must use a valid reserved bit",
        ));
    }
    if !name[3].is_ascii_lowercase() {
        return Err(PyValueError::new_err(
            "chunk name must be a safe-to-copy ancillary PNG chunk",
        ));
    }
    if matches!(
        &name,
        b"IHDR" | b"PLTE" | b"IDAT" | b"IEND" | b"tRNS" | b"iCCP"
    ) {
        return Err(PyValueError::new_err(
            "chunk name is reserved for structured RawImage data",
        ));
    }
    Ok(name)
}

fn validate_indexed_pixels(
    data: &[u8],
    width: u32,
    height: u32,
    palette_len: usize,
    bit_depth: oxi::BitDepth,
) -> PyResult<()> {
    let max_palette_len = 1_usize << bit_depth_value(bit_depth);
    if palette_len > max_palette_len {
        return Err(PyValueError::new_err(format!(
            "palette length must be at most {max_palette_len} for this bit depth"
        )));
    }

    let bit_depth = usize::from(bit_depth_value(bit_depth));
    if bit_depth > 8 {
        return Ok(());
    }
    let width = width as usize;
    let row_bytes = (width * bit_depth).div_ceil(8);
    let mask = u8::try_from((1_u16 << bit_depth) - 1)
        .map_err(|_| PyValueError::new_err("bit depth mask must fit in one byte"))?;

    for row in 0..height as usize {
        let start = row * row_bytes;
        let end = start + row_bytes;
        if end > data.len() {
            break;
        }
        let row_data = &data[start..end];
        for x in 0..width {
            let byte = row_data[x * bit_depth / 8];
            let shift = 8 - bit_depth - (x * bit_depth % 8);
            let index = (byte >> shift) & mask;
            if usize::from(index) >= palette_len {
                return Err(PyValueError::new_err(
                    "pixel index must be less than palette length",
                ));
            }
        }
    }
    Ok(())
}

fn raw_channels_per_pixel(color_type: &oxi::ColorType) -> u8 {
    match color_type {
        oxi::ColorType::Grayscale { .. } | oxi::ColorType::Indexed { .. } => 1,
        oxi::ColorType::RGB { .. } => 3,
        oxi::ColorType::GrayscaleAlpha => 2,
        oxi::ColorType::RGBA => 4,
    }
}

fn validate_raw_dimensions(width: u32, height: u32) -> PyResult<()> {
    if width == 0 || height == 0 {
        return Err(PyValueError::new_err(
            "raw image dimensions must be greater than 0",
        ));
    }
    Ok(())
}

fn validate_raw_image_data_length(
    width: u32,
    height: u32,
    color_type: &oxi::ColorType,
    bit_depth: oxi::BitDepth,
) -> PyResult<()> {
    let channels = raw_channels_per_pixel(color_type);
    let bpp = u128::from(bit_depth as u16) * u128::from(channels);
    let row_bits = bpp
        .checked_mul(u128::from(width))
        .ok_or_else(|| PyValueError::new_err("raw image data length overflow"))?;
    let row_bytes = row_bits.div_ceil(8);
    let expected_len = row_bytes
        .checked_mul(u128::from(height))
        .ok_or_else(|| PyValueError::new_err("raw image data length overflow"))?;
    let max_len = usize::MAX as u128;
    if expected_len > max_len {
        return Err(PyValueError::new_err(
            "raw image data length is too large for this platform",
        ));
    }

    if row_bytes == 0 || expected_len == 0 {
        return Err(PyValueError::new_err("raw image data length is too large"));
    }

    Ok(())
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

fn parse_palette(value: Option<&Bound<'_, PyAny>>) -> PyResult<Vec<oxi::RGBA8>> {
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

fn parse_color_type(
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

/// Raw image data for creating optimized PNG bytes.
#[pyclass(name = "RawImage")]
pub(crate) struct PyRawImage {
    inner: oxi::RawImage,
}

impl PyRawImage {
    fn new_stable(args: &Bound<'_, PyTuple>, kwargs: Option<&Bound<'_, PyDict>>) -> PyResult<Self> {
        Self::reject_extra_kwargs(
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
        let width = extract_u32_strict(
            &Self::raw_image_required_arg(args, kwargs, 0, "width")?,
            "width",
        )?;
        let height = extract_u32_strict(
            &Self::raw_image_required_arg(args, kwargs, 1, "height")?,
            "height",
        )?;
        let color_type = Self::raw_image_required_arg(args, kwargs, 2, "color_type")?;
        let bit_depth = Self::raw_image_required_arg(args, kwargs, 3, "bit_depth")?;
        let data = Self::raw_image_required_arg(args, kwargs, 4, "data")?;
        let palette = Self::raw_image_kwarg(kwargs, "palette")?;
        let transparent = Self::raw_image_kwarg(kwargs, "transparent")?;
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

    fn new_pyoxipng_compat(
        args: &Bound<'_, PyTuple>,
        kwargs: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<Self> {
        warn_pyoxipng_compat(args.py())?;

        let data = args.get_item(0)?;
        let width = extract_u32_strict(&args.get_item(1)?, "width")?;
        let height = extract_u32_strict(&args.get_item(2)?, "height")?;
        let color_type = match Self::raw_image_kwarg(kwargs, "color_type")? {
            Some(color_type) => {
                if !is_oxipng_compat_type(&color_type, "_CompatColorType")? {
                    return Err(PyTypeError::new_err(
                        "color_type must be created by ColorType compatibility factories",
                    ));
                }
                Some(color_type)
            }
            None => None,
        };
        let bit_depth_opt = Self::raw_image_kwarg(kwargs, "bit_depth")?;
        Self::reject_extra_kwargs(kwargs, &["color_type", "bit_depth"])?;

        let bit_depth = if let Some(bit_depth) = bit_depth_opt {
            parse_bit_depth(&bit_depth)?
        } else if let Some(color_type) = &color_type {
            let raw_bit_depth = py_int_attr(color_type, "bit_depth")?.ok_or_else(|| {
                PyValueError::new_err("color_type compatibility object missing bit_depth")
            })?;
            let raw_bit_depth = u8::try_from(raw_bit_depth)
                .map_err(|_| PyValueError::new_err("bit_depth must be one of: 1, 2, 4, 8, 16"))?;
            oxi::BitDepth::try_from(raw_bit_depth)
                .map_err(|_| PyValueError::new_err("bit_depth must be one of: 1, 2, 4, 8, 16"))?
        } else {
            oxi::BitDepth::Eight
        };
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
        let keyword_value = Self::raw_image_kwarg(kwargs, name)?;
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

    fn from_parts(
        width: u32,
        height: u32,
        color_type: &Bound<'_, PyAny>,
        bit_depth: &Bound<'_, PyAny>,
        data: &Bound<'_, PyAny>,
        palette: Option<&Bound<'_, PyAny>>,
        transparent: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<Self> {
        let bit_depth = parse_bit_depth(bit_depth)?;
        let color_type = parse_color_type(color_type, bit_depth, palette, transparent)?;
        validate_raw_dimensions(width, height)?;
        let data = bytes_like_to_vec(data)?;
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
