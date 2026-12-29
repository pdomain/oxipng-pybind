use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

pub(super) fn bit_depth_value(bit_depth: oxi::BitDepth) -> u8 {
    bit_depth as u8
}

fn max_sample_value(bit_depth: oxi::BitDepth) -> u16 {
    match bit_depth_value(bit_depth) {
        16 => u16::MAX,
        value => (1_u16 << value) - 1,
    }
}

pub(super) fn validate_transparent_value(value: u16, bit_depth: oxi::BitDepth) -> PyResult<()> {
    let max = max_sample_value(bit_depth);
    if value > max {
        return Err(PyValueError::new_err(format!(
            "transparent values must be between 0 and {max} for this bit depth"
        )));
    }
    Ok(())
}

pub(super) fn validate_png_chunk_name(name: [u8; 4]) -> PyResult<[u8; 4]> {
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

pub(super) fn validate_indexed_pixels(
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

pub(super) fn validate_raw_dimensions(width: u32, height: u32) -> PyResult<()> {
    if width == 0 || height == 0 {
        return Err(PyValueError::new_err(
            "raw image dimensions must be greater than 0",
        ));
    }
    Ok(())
}

pub(super) fn validate_raw_image_data_length(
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
