mod errors;
mod optimization;
mod options;
mod python_values;
mod raw_image;

use optimization::{analyze, optimize, optimize_from_memory, PyOptimizationResult};
use pyo3::create_exception;
use pyo3::exceptions::PyException;
use pyo3::prelude::*;
use raw_image::PyRawImage;

create_exception!(oxipng, PngError, PyException);

#[pymodule]
#[pyo3(name = "_oxipng")]
fn oxipng_extension(py: Python<'_>, module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("PngError", py.get_type::<PngError>())?;
    module.add_class::<PyRawImage>()?;
    module.add_class::<PyOptimizationResult>()?;
    module.add_function(wrap_pyfunction!(analyze, module)?)?;
    module.add_function(wrap_pyfunction!(optimize, module)?)?;
    module.add_function(wrap_pyfunction!(optimize_from_memory, module)?)?;
    Ok(())
}
