//! Borrowed row projections and deferred live structured-value conversion.
use std::collections::VecDeque;

use pyo3::types::PyTuple;

use super::*;

fn project<T>(
    sheet: &Worksheet,
    row: crate::engine::RowIndex,
    first: u32,
    last: u32,
    mut convert: impl FnMut(&CellValue) -> PyResult<T>,
) -> PyResult<Vec<T>> {
    let mut cells = sheet
        .row_cells(row)
        .skip_while(|cell| cell.address.column.get() < first)
        .take_while(|cell| cell.address.column.get() <= last)
        .peekable();
    let mut values = Vec::with_capacity((last - first + 1) as usize);
    for column in first..=last {
        let value = cells
            .next_if(|cell| cell.address.column.get() == column)
            .map_or(&CellValue::Empty, |cell| &cell.value);
        values.push(convert(value)?);
    }
    Ok(values)
}

/// The cells of one row from `first` to `last`, each converted by `convert`.
pub(super) fn map<T>(
    sheet: &NativeSheet,
    row: u32,
    first: u32,
    last: u32,
    create_missing: bool,
    mut convert: impl FnMut(&CellValue) -> PyResult<T>,
) -> PyResult<Vec<T>> {
    let row_index = CellAddress::new(row, first).map_err(failure)?.row;
    CellAddress::new(row, last).map_err(failure)?;
    if first > last {
        return Ok(Vec::new());
    }
    if !create_missing {
        return sheet.with(|sheet| project(sheet, row_index, first, last, convert));
    }
    sheet.with_mut(|sheet| {
        let mut values = Vec::with_capacity((last - first + 1) as usize);
        for column in first..=last {
            let address = CellAddress::new(row, column).map_err(failure)?;
            if create_missing
                && sheet.get(address).is_none()
                && sheet.merged_ranges().virtual_style(address).is_none()
            {
                sheet
                    .set(Cell {
                        address,
                        value: CellValue::Empty,
                        style: StyleId::new(0),
                    })
                    .map_err(failure)?;
            }
            values.push(convert(
                sheet
                    .get(address)
                    .map_or(&CellValue::Empty, |cell| &cell.value),
            )?);
        }
        Ok(values)
    })
}

/// Final Python values for one row. Structured formulas and rich text stay
/// live cell views: they are None here and their columns are returned.
pub(super) fn values(
    sheet: &NativeSheet,
    py: Python<'_>,
    row: u32,
    first: u32,
    last: u32,
    create_missing: bool,
) -> PyResult<DecodedValues> {
    decoded_values(py, |convert| {
        map(sheet, row, first, last, create_missing, convert)
    })
}

fn decoded_values(
    py: Python<'_>,
    project: impl FnOnce(&mut dyn FnMut(&CellValue) -> PyResult<Py<PyAny>>) -> PyResult<Vec<Py<PyAny>>>,
) -> PyResult<DecodedValues> {
    let mut column = 0;
    let mut bound = None;
    let mut decoder = None;
    let values = project(&mut |value| {
        let live = match value.unannotated() {
            CellValue::RichText(_) => true,
            CellValue::Formula(formula) => matches!(
                formula.formula_type(),
                FormulaType::Array | FormulaType::DataTable
            ),
            _ => false,
        };
        column += 1;
        if live {
            bound.get_or_insert_with(Vec::new).push(column - 1);
            return Ok(py.None());
        }
        read_value(py, value, &mut decoder)
    })?;
    Ok((values, bound))
}

#[pyclass]
pub(crate) struct AdapterValueRows {
    sheet: NativeSheet,
    book: SharedLoaded,
    id: SheetId,
    next: u32,
    end: u32,
    first: u32,
    last: u32,
    revision: u64,
    cache: VecDeque<DecodedValues>,
    cell: Py<PyAny>,
}

impl AdapterValueRows {
    pub(super) fn new(
        sheet: NativeSheet,
        book: SharedLoaded,
        id: SheetId,
        start: CellAddress,
        end: CellAddress,
        cell: Py<PyAny>,
    ) -> Self {
        Self {
            sheet,
            book,
            id,
            next: start.row.get(),
            end: end.row.get(),
            first: start.column.get(),
            last: end.column.get(),
            revision: 0,
            cache: VecDeque::new(),
            cell,
        }
    }

    fn next_values(&mut self, py: Python<'_>) -> PyResult<DecodedValues> {
        let storage = lock(&self.sheet.storage)?;
        let state = lock(&self.book)?;
        let book = state.as_ref().ok_or_else(closed)?;
        if !matches!(&*storage, SheetStorage::Loaded { .. }) {
            drop(state);
            drop(storage);
            self.cache.clear();
            return values(&self.sheet, py, self.next, self.first, self.last, true);
        }
        if self.revision != state.revision {
            self.revision = state.revision;
            self.cache.clear();
        }
        if self.cache.is_empty() {
            let sheet = book.model().sheet(self.id).map_err(failure)?;
            let rows = (512 / (self.last - self.first + 1)).clamp(1, 64);
            let last = self.end.min(self.next + rows - 1);
            for row in self.next..=last {
                let row = CellAddress::new(row, self.first).map_err(failure)?.row;
                match decoded_values(py, |convert| {
                    project(sheet, row, self.first, self.last, convert)
                }) {
                    Ok(values) => self.cache.push_back(values),
                    // Retry the failed projection only when that row is requested.
                    Err(_) if !self.cache.is_empty() => break,
                    Err(err) => return Err(err),
                }
            }
        }
        self.cache.pop_front().ok_or_else(closed)
    }
}

#[pymethods]
impl AdapterValueRows {
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    fn __next__<'py>(&mut self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyTuple>>> {
        if self.next > self.end {
            return Ok(None);
        }
        let row = self.next;
        let (mut values, live) = self.next_values(py)?;
        self.next += 1;
        if let Some(live) = live {
            for column in live {
                values[column as usize] = self
                    .cell
                    .bind(py)
                    .call1((row + 1, self.first + column + 1))?
                    .getattr("value")?
                    .unbind();
            }
        }
        PyTuple::new(py, values).map(Some)
    }
}
