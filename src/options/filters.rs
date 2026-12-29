use crate::python_values::{is_oxipng_compat_type, value_as_string};
use indexmap::IndexSet;
use pyo3::exceptions::{PyAttributeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyList, PySet, PyString, PyTuple};

fn enum_value_is_present(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    match value.getattr("value") {
        Ok(_) => Ok(true),
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => Ok(false),
        Err(error) => Err(error),
    }
}

fn parse_filter_strategy(value: &Bound<'_, PyAny>) -> PyResult<oxi::FilterStrategy> {
    match value_as_string(value, "filter")?.as_str() {
        "none" | "0" => Ok(oxi::FilterStrategy::NONE),
        "sub" | "1" => Ok(oxi::FilterStrategy::SUB),
        "up" | "2" => Ok(oxi::FilterStrategy::UP),
        "average" | "3" => Ok(oxi::FilterStrategy::AVERAGE),
        "paeth" | "4" => Ok(oxi::FilterStrategy::PAETH),
        "minsum" | "5" => Ok(oxi::FilterStrategy::MinSum),
        "entropy" | "6" => Ok(oxi::FilterStrategy::Entropy),
        "bigrams" | "7" => Ok(oxi::FilterStrategy::Bigrams),
        "bigent" | "8" => Ok(oxi::FilterStrategy::BigEnt),
        "brute" | "9" => Ok(oxi::FilterStrategy::Brute {
            num_lines: 3,
            level: 1,
        }),
        _ => Err(PyValueError::new_err(
            "filter must be one of: none, sub, up, average, paeth, minsum, entropy, bigrams, bigent, brute, 0-9",
        )),
    }
}

fn parse_basic_row_filter(value: &str) -> PyResult<oxi::RowFilter> {
    match value {
        "none" | "0" => Ok(oxi::RowFilter::None),
        "sub" | "1" => Ok(oxi::RowFilter::Sub),
        "up" | "2" => Ok(oxi::RowFilter::Up),
        "average" | "3" => Ok(oxi::RowFilter::Average),
        "paeth" | "4" => Ok(oxi::RowFilter::Paeth),
        _ => Err(PyValueError::new_err(
            "predefined filter entries must be one of: none, sub, up, average, paeth, 0-4",
        )),
    }
}

fn parse_predefined_filters(value: &Bound<'_, PyAny>) -> PyResult<oxi::FilterStrategy> {
    let filters = value
        .getattr("filters")?
        .cast_into::<PyTuple>()
        .map_err(|_| PyValueError::new_err("predefined filter entries must be a tuple"))?;
    if filters.is_empty() {
        return Err(PyValueError::new_err("predefined filter must not be empty"));
    }

    let mut parsed = Vec::with_capacity(filters.len());
    for item in filters.iter() {
        let filter: String = item.extract()?;
        parsed.push(parse_basic_row_filter(&filter)?);
    }
    Ok(oxi::FilterStrategy::Predefined(parsed))
}

pub(super) fn parse_filters(value: &Bound<'_, PyAny>) -> PyResult<IndexSet<oxi::FilterStrategy>> {
    if is_oxipng_compat_type(value, "_PredefinedFilters")? {
        return Ok(IndexSet::from([parse_predefined_filters(value)?]));
    }

    if value.cast::<PyString>().is_ok() || enum_value_is_present(value)? {
        return Ok(IndexSet::from([parse_filter_strategy(value)?]));
    }

    if let Ok(list) = value.cast::<PyList>() {
        return parse_filter_items(list.is_empty(), list);
    }
    if let Ok(tuple) = value.cast::<PyTuple>() {
        return parse_filter_items(tuple.is_empty(), tuple);
    }
    if let Ok(set) = value.cast::<PySet>() {
        return parse_filter_items(set.is_empty(), set);
    }

    Err(PyValueError::new_err(
        "filter must be a string, enum value, or non-empty sequence",
    ))
}

/// `is_empty` comes from the collection: a set iterator's length is only a hint.
fn parse_filter_items<'py>(
    is_empty: bool,
    items: impl IntoIterator<Item = Bound<'py, PyAny>>,
) -> PyResult<IndexSet<oxi::FilterStrategy>> {
    if is_empty {
        return Err(PyValueError::new_err("filter must not be empty"));
    }
    items
        .into_iter()
        .map(|item| parse_filter_strategy(&item))
        .collect()
}
