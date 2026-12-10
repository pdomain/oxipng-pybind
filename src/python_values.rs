// PyO3 exposes the buffer API for full CPython builds and Python 3.11+ ABI3.
#[cfg(any(not(Py_LIMITED_API), Py_3_11))]
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyByteArray, PyBytes, PyMemoryView, PyString};

pub(crate) fn value_as_string(value: &Bound<'_, PyAny>, option: &str) -> PyResult<String> {
    if let Ok(text) = value.cast::<PyString>() {
        return Ok(text.to_str()?.to_owned());
    }

    match value.getattr("value") {
        Ok(enum_value) => {
            if let Ok(text) = enum_value.cast::<PyString>() {
                return Ok(text.to_str()?.to_owned());
            }
        }
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => {}
        Err(error) => return Err(error),
    }

    Err(PyValueError::new_err(format!(
        "{option} must be a string or enum value"
    )))
}

pub(crate) fn is_bool(value: &Bound<'_, PyAny>) -> bool {
    value.is_instance_of::<PyBool>() || unsafe { ffi::PyBool_Check(value.as_ptr()) != 0 }
}

pub(crate) fn reject_bool(value: &Bound<'_, PyAny>, context: &str) -> PyResult<()> {
    if is_bool(value) {
        return Err(PyTypeError::new_err(format!(
            "{context} must be an integer"
        )));
    }
    Ok(())
}

pub(crate) fn extract_u32_strict(value: &Bound<'_, PyAny>, context: &str) -> PyResult<u32> {
    reject_bool(value, context)?;
    value
        .extract()
        .map_err(|_| PyValueError::new_err(format!("{context} must be an integer")))
}

fn is_memoryview(value: &Bound<'_, PyAny>) -> bool {
    value.cast::<PyMemoryView>().is_ok()
}

pub(crate) fn bytes_like_to_vec(data: &Bound<'_, PyAny>) -> PyResult<Vec<u8>> {
    if let Ok(bytes) = data.cast::<PyBytes>() {
        return Ok(bytes.as_bytes().to_vec());
    }
    if let Ok(bytearray) = data.cast::<PyByteArray>() {
        return Ok(unsafe { bytearray.as_bytes() }.to_vec());
    }
    if is_memoryview(data) {
        return bytes_like_to_vec_memoryview(data);
    }
    Err(PyTypeError::new_err(
        "data must be bytes, bytearray, or memoryview",
    ))
}

#[cfg(any(not(Py_LIMITED_API), Py_3_11))]
fn bytes_like_to_vec_memoryview(data: &Bound<'_, PyAny>) -> PyResult<Vec<u8>> {
    if let Ok(buffer) = PyBuffer::<u8>::get(data) {
        return buffer.to_vec(data.py());
    }
    let to_bytes = data.call_method0("tobytes")?;
    to_bytes.extract()
}

#[cfg(all(Py_LIMITED_API, not(Py_3_11)))]
fn bytes_like_to_vec_memoryview(data: &Bound<'_, PyAny>) -> PyResult<Vec<u8>> {
    let to_bytes = data.call_method0("tobytes")?;
    to_bytes.extract()
}

pub(crate) fn is_bytes_like(value: &Bound<'_, PyAny>) -> bool {
    if value.cast::<PyBytes>().is_ok() || value.cast::<PyByteArray>().is_ok() {
        return true;
    }
    is_memoryview(value)
}

pub(crate) fn is_oxipng_compat_type(value: &Bound<'_, PyAny>, qualname: &str) -> PyResult<bool> {
    let value_type = value.get_type();
    let module = value_type.module()?.to_str()?.to_owned();
    let actual_qualname = value_type.qualname()?.to_str()?.to_owned();
    let helper_qualname = qualname.trim_start_matches('_');
    Ok((module == "oxipng" && actual_qualname == qualname)
        || (module == "oxipng._pyoxipng_compat" && actual_qualname == helper_qualname))
}

pub(crate) fn py_string_attr(value: &Bound<'_, PyAny>, name: &str) -> PyResult<Option<String>> {
    match value.getattr(name) {
        Ok(attr) => Ok(Some(attr.extract()?)),
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => Ok(None),
        Err(error) => Err(error),
    }
}

pub(crate) fn py_int_attr(value: &Bound<'_, PyAny>, name: &str) -> PyResult<Option<i64>> {
    match value.getattr(name) {
        Ok(attr) => Ok(Some(attr.extract()?)),
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => Ok(None),
        Err(error) => Err(error),
    }
}
