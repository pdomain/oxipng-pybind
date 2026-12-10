use crate::errors::map_png_error;
use crate::options::{parse_options, ParseMode};
use crate::python_values::bytes_like_to_vec;
use pyo3::exceptions::{PyFileExistsError, PyOSError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;
use std::fs::{self, OpenOptions};
use std::io;
use std::path::PathBuf;

fn backup_path_for(input: &std::path::Path) -> PathBuf {
    let mut backup = input.as_os_str().to_os_string();
    backup.push(".bak");
    PathBuf::from(backup)
}

fn create_backup(input: &std::path::Path) -> io::Result<PathBuf> {
    let backup = backup_path_for(input);
    let mut source = fs::File::open(input)?;
    let mut destination = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&backup)?;
    io::copy(&mut source, &mut destination)?;
    Ok(backup)
}

/// PNG optimization sizes from a dry run.
#[pyclass(name = "OptimizationResult", frozen)]
pub(crate) struct PyOptimizationResult {
    original_size: usize,
    optimized_size: usize,
}

#[pymethods]
impl PyOptimizationResult {
    #[getter]
    fn original_size(&self) -> usize {
        self.original_size
    }

    #[getter]
    fn optimized_size(&self) -> usize {
        self.optimized_size
    }
}

/// Optimize a PNG file on disk.
#[pyfunction]
#[pyo3(signature = (input, output=None, **kwargs))]
#[pyo3(
    text_signature = "(input, output=None, *, level=2, interlace=None, strip=None, deflate=None, filter=None, fix_errors=False, force=False, backup=False, preserve_attrs=False, optimize_alpha=None, bit_depth_reduction=None, color_type_reduction=None, palette_reduction=None, grayscale_reduction=None, idat_recoding=None, scale_16=None, fast_evaluation=None, timeout=None, max_decompressed_size=None)"
)]
pub(crate) fn optimize(
    py: Python<'_>,
    input: PathBuf,
    output: Option<PathBuf>,
    kwargs: Option<&Bound<'_, PyDict>>,
) -> PyResult<()> {
    let parsed = parse_options(kwargs, ParseMode::File)?;

    if parsed.backup && output.is_some() {
        return Err(PyValueError::new_err(
            "backup=True requires in-place optimization",
        ));
    }

    if parsed.backup {
        let backup_input = input.clone();
        py.detach(move || create_backup(&backup_input))
            .map_err(|error| {
                if error.kind() == io::ErrorKind::AlreadyExists {
                    PyFileExistsError::new_err(backup_path_for(&input).display().to_string())
                } else {
                    PyOSError::new_err(error)
                }
            })?;
    }

    let input_file = oxi::InFile::Path(input);
    let output_file = oxi::OutFile::Path {
        path: output,
        preserve_attrs: parsed.preserve_attrs,
    };

    py.detach(move || oxi::optimize(&input_file, &output_file, &parsed.options))
        .map_err(map_png_error)?;
    Ok(())
}

/// Return PNG optimization sizes without writing output.
#[pyfunction]
#[pyo3(signature = (input, **kwargs))]
#[pyo3(
    text_signature = "(input, *, level=2, interlace=None, strip=None, deflate=None, filter=None, fix_errors=False, force=False, optimize_alpha=None, bit_depth_reduction=None, color_type_reduction=None, palette_reduction=None, grayscale_reduction=None, idat_recoding=None, scale_16=None, fast_evaluation=None, timeout=None, max_decompressed_size=None)"
)]
pub(crate) fn analyze(
    py: Python<'_>,
    input: PathBuf,
    kwargs: Option<&Bound<'_, PyDict>>,
) -> PyResult<PyOptimizationResult> {
    let parsed = parse_options(kwargs, ParseMode::Memory)?;
    let input_file = oxi::InFile::Path(input);
    let output_file = oxi::OutFile::None;

    let (original_size, optimized_size) = py
        .detach(move || oxi::optimize(&input_file, &output_file, &parsed.options))
        .map_err(map_png_error)?;

    Ok(PyOptimizationResult {
        original_size,
        optimized_size,
    })
}

/// Optimize PNG bytes in memory.
#[pyfunction]
#[pyo3(signature = (data, **kwargs))]
#[pyo3(
    text_signature = "(data, *, level=2, interlace=None, strip=None, deflate=None, filter=None, fix_errors=False, force=False, optimize_alpha=None, bit_depth_reduction=None, color_type_reduction=None, palette_reduction=None, grayscale_reduction=None, idat_recoding=None, scale_16=None, fast_evaluation=None, timeout=None, max_decompressed_size=None)"
)]
pub(crate) fn optimize_from_memory(
    py: Python<'_>,
    data: &Bound<'_, PyAny>,
    kwargs: Option<&Bound<'_, PyDict>>,
) -> PyResult<Vec<u8>> {
    let data = bytes_like_to_vec(data)?;
    let parsed = parse_options(kwargs, ParseMode::Memory)?;

    py.detach(move || oxi::optimize_from_memory(&data, &parsed.options))
        .map_err(map_png_error)
}
