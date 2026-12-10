use crate::PngError;
use pyo3::exceptions::{PyFileNotFoundError, PyOSError};
use pyo3::PyErr;
use std::io;

pub(crate) fn map_png_error(error: oxi::PngError) -> PyErr {
    match error {
        oxi::PngError::ReadFailed(_, error) | oxi::PngError::WriteFailed(_, error) => {
            if error.kind() == io::ErrorKind::NotFound {
                PyFileNotFoundError::new_err(error.to_string())
            } else {
                PyOSError::new_err(error)
            }
        }
        error => PngError::new_err(error.to_string()),
    }
}
