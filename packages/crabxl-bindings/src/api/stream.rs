//! `crabxl_bindings._native.ApiReader` and `ApiWriter`: streaming reads and writes.

use super::convert::{
    Converted, Modes, Phase, error, raise, row_from_python, style_from_python, to_python, write_row,
};
use super::workbook::{conditional_format_from_python, open_options, validation_from_python};
use crabxl::read::{Reader, Row, RowOptions, Rows};
use crabxl::write::{WriteOptions, Writer};
use crabxl::{OpenOptions, Span, Value};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyList, PyTuple};
use std::future::{Future, poll_fn};
use std::io::Cursor;
use std::path::PathBuf;
use std::pin::Pin;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, SyncSender, sync_channel};
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll, Waker};

#[derive(Clone)]
enum Source {
    Path(PathBuf),
    Bytes(Arc<Vec<u8>>),
}

impl Source {
    fn open(&self, options: &OpenOptions) -> crabxl::Result<Reader> {
        match self {
            Self::Path(path) => Reader::open_with(path, options),
            Self::Bytes(bytes) => Reader::from_reader(Cursor::new(bytes.as_ref().clone()), options),
        }
    }
}

#[pyclass(frozen, module = "crabxl_bindings._native")]
pub(crate) struct ApiReader {
    source: Source,
    options: OpenOptions,
    modes: Modes,
    names: Vec<String>,
    closed: AtomicBool,
}

#[pymethods]
impl ApiReader {
    #[staticmethod]
    #[pyo3(signature = (path, data, limits, exact_numbers, serial_dates))]
    fn open(
        py: Python<'_>,
        path: Option<PathBuf>,
        data: Option<Vec<u8>>,
        limits: &str,
        exact_numbers: bool,
        serial_dates: bool,
    ) -> PyResult<Self> {
        let options = open_options(limits, None, "reject", exact_numbers)?;
        let source = match (path, data) {
            (Some(path), _) => Source::Path(path),
            (None, Some(data)) => Source::Bytes(Arc::new(data)),
            _ => {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "Give a path or bytes",
                ));
            }
        };
        let reader = py
            .detach(|| source.open(&options))
            .map_err(|e| raise(py, e, Phase::Open))?;
        Ok(Self {
            names: reader.sheet_names(),
            source,
            options,
            closed: AtomicBool::new(false),
            modes: Modes {
                exact_numbers,
                serial_dates,
            },
        })
    }
    fn sheet_names(&self) -> Vec<String> {
        self.names.clone()
    }
    fn close(&self) {
        self.closed.store(true, Ordering::Relaxed);
    }
    fn is_closed(&self) -> bool {
        self.closed.load(Ordering::Relaxed)
    }
    fn iter_rows(
        slf: Py<Self>,
        py: Python<'_>,
        sheet: String,
        columns: Option<String>,
        skip: u32,
        limit: Option<u32>,
    ) -> PyResult<ApiRowIter> {
        Ok(ApiRowIter {
            reader: slf,
            row_type: py.import("crabxl.read")?.getattr("Row")?.unbind(),
            start: Some(RowStart {
                sheet,
                columns,
                skip,
                limit,
            }),
            stream: None,
            pending: Vec::new().into_iter(),
        })
    }
    /// Start a row stream, prefetching at most two batches on a background
    /// thread when more than one CPU is available.
    #[pyo3(signature = (sheet, columns=None, skip=0, limit=None, batch=1024))]
    fn rows(
        &self,
        py: Python<'_>,
        sheet: String,
        columns: Option<String>,
        skip: u32,
        limit: Option<u32>,
        batch: usize,
    ) -> PyResult<ApiRowStream> {
        let mut options = RowOptions::new().with_skip_rows(skip);
        if let Some(columns) = &columns {
            options = options
                .with_columns(columns.as_str())
                .map_err(|e| raise(py, e, Phase::Edit))?;
        }
        if let Some(limit) = limit {
            if limit == 0 {
                return Err(error(py, "InvalidInputError", "limit must be at least 1"));
            }
            options = options.with_max_rows(limit);
        }
        let batch = batch.clamp(1, 1 << 16);
        let cancel = Arc::new(AtomicBool::new(false));
        let source = self.source.clone();
        let open = self.options.clone();
        let input = if std::thread::available_parallelism().is_ok_and(|count| count.get() == 1) {
            StreamInput::Pull(PullRows::new(
                source,
                open,
                sheet,
                options,
                batch,
                Arc::clone(&cancel),
            ))
        } else {
            let (sender, receiver) = sync_channel(2);
            let worker_cancel = Arc::clone(&cancel);
            std::thread::spawn(move || {
                stream(source, open, sheet, options, batch, sender, worker_cancel)
            });
            StreamInput::Worker(receiver)
        };
        Ok(ApiRowStream {
            input: Mutex::new(Some(input)),
            cancel,
            modes: self.modes,
        })
    }
}

type BatchRow = (u32, Vec<Value>, Vec<Option<String>>);
type Batch = Vec<BatchRow>;

fn read_batch(
    rows: &mut Rows<'_>,
    row: &mut Row,
    batch: usize,
    cancel: &AtomicBool,
) -> crabxl::Result<Option<Batch>> {
    let mut pending = Vec::with_capacity(batch);
    while pending.len() < batch && !cancel.load(Ordering::Relaxed) && rows.read_into(row)? {
        let width = row.values().len();
        let formulas = if let Some(first) = (0..width).find(|&index| row.formula(index).is_some()) {
            let mut formulas = Vec::with_capacity(width);
            formulas.resize_with(first, || None);
            formulas.extend(
                (first..width).map(|index| row.formula(index).map(|f| f.text().to_owned())),
            );
            formulas
        } else {
            Vec::new()
        };
        pending.push((row.index(), row.values().to_vec(), formulas));
    }
    Ok((!pending.is_empty()).then_some(pending))
}

fn stream(
    source: Source,
    options: OpenOptions,
    sheet: String,
    rows: RowOptions,
    batch: usize,
    sender: SyncSender<crabxl::Result<Batch>>,
    cancel: Arc<AtomicBool>,
) {
    let run = || -> crabxl::Result<()> {
        let mut reader = source.open(&options)?;
        let mut stream = reader.rows(&sheet, &rows)?;
        let mut row = Row::new();
        while let Some(pending) = read_batch(&mut stream, &mut row, batch, &cancel)? {
            if sender.send(Ok(pending)).is_err() {
                return Ok(());
            }
        }
        Ok(())
    };
    if let Err(error) = run() {
        let _ = sender.send(Err(error));
    }
}

struct PullRows {
    driver: Pin<Box<dyn Future<Output = crabxl::Result<()>> + Send>>,
    ready: Receiver<Batch>,
}

impl PullRows {
    fn new(
        source: Source,
        open: OpenOptions,
        sheet: String,
        options: RowOptions,
        batch: usize,
        cancel: Arc<AtomicBool>,
    ) -> Self {
        let (send, ready) = sync_channel(1);
        // The pinned future owns the reader and keeps its borrowed stream across yields.
        let driver = Box::pin(async move {
            let mut reader = source.open(&open)?;
            let mut rows = reader.rows(&sheet, &options)?;
            let mut row = Row::new();
            while let Some(batch) = read_batch(&mut rows, &mut row, batch, &cancel)? {
                if send.try_send(batch).is_err() {
                    break;
                }
                let mut yielded = false;
                poll_fn(|cx| {
                    if std::mem::replace(&mut yielded, true) {
                        Poll::Ready(())
                    } else {
                        cx.waker().wake_by_ref();
                        Poll::Pending
                    }
                })
                .await;
            }
            Ok(())
        });
        Self { driver, ready }
    }

    fn receive(&mut self) -> crabxl::Result<Option<Batch>> {
        match self
            .driver
            .as_mut()
            .poll(&mut Context::from_waker(Waker::noop()))
        {
            Poll::Pending => Ok(self.ready.try_recv().ok()),
            Poll::Ready(result) => result.map(|()| None),
        }
    }
}

enum StreamInput {
    Pull(PullRows),
    Worker(Receiver<crabxl::Result<Batch>>),
}

#[pyclass(frozen, module = "crabxl_bindings._native")]
pub(crate) struct ApiRowStream {
    input: Mutex<Option<StreamInput>>,
    cancel: Arc<AtomicBool>,
    modes: Modes,
}

impl ApiRowStream {
    fn receive(&self, py: Python<'_>) -> PyResult<Option<Batch>> {
        let received = py.detach(|| {
            let Ok(mut guard) = self.input.lock() else {
                return Ok(None);
            };
            let received = match guard.as_mut() {
                Some(StreamInput::Pull(rows)) => rows.receive(),
                Some(StreamInput::Worker(receiver)) => receiver.recv().ok().transpose(),
                _ => Ok(None),
            };
            if !matches!(received, Ok(Some(_))) {
                self.cancel.store(true, Ordering::Relaxed);
                guard.take();
            }
            received
        });
        received.map_err(|failure| raise(py, failure, Phase::Open))
    }

    fn convert_row<'py>(
        &self,
        py: Python<'py>,
        (index, values, formulas): BatchRow,
    ) -> PyResult<(u32, Bound<'py, PyTuple>, Py<PyAny>)> {
        let values = values
            .iter()
            .map(|value| to_python(py, value, self.modes))
            .collect::<PyResult<Vec<_>>>()?;
        let formulas = if formulas.is_empty() {
            py.None()
        } else {
            PyTuple::new(py, formulas)?.into_any().unbind()
        };
        Ok((index, PyTuple::new(py, values)?, formulas))
    }
}

#[pymethods]
impl ApiRowStream {
    /// The next batch as a list of `(index, values, formulas)` tuples, or
    /// `None` after the last row.
    fn next_batch<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyList>>> {
        let Some(batch) = self.receive(py)? else {
            return Ok(None);
        };
        let list = PyList::empty(py);
        for row in batch {
            list.append(self.convert_row(py, row)?)?;
        }
        Ok(Some(list))
    }
    /// Stop the stream and release its thread.
    fn close(&self) {
        self.cancel.store(true, Ordering::Relaxed);
        if let Ok(mut guard) = self.input.lock() {
            guard.take();
        }
    }
}

impl Drop for ApiRowStream {
    fn drop(&mut self) {
        self.cancel.store(true, Ordering::Relaxed);
    }
}

struct RowStart {
    sheet: String,
    columns: Option<String>,
    skip: u32,
    limit: Option<u32>,
}

#[pyclass(module = "crabxl_bindings._native")]
pub(crate) struct ApiRowIter {
    reader: Py<ApiReader>,
    row_type: Py<PyAny>,
    start: Option<RowStart>,
    stream: Option<ApiRowStream>,
    pending: std::vec::IntoIter<BatchRow>,
}

impl ApiRowIter {
    fn next_row<'py>(&mut self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyAny>>> {
        let reader = self.reader.get();
        if let Some(start) = self.start.take() {
            self.stream = Some(reader.rows(
                py,
                start.sheet,
                start.columns,
                start.skip,
                start.limit,
                1024,
            )?);
        }
        let Some(stream) = &self.stream else {
            return Ok(None);
        };
        let row = if let Some(row) = self.pending.next() {
            Some(row)
        } else {
            if reader.is_closed() {
                return Err(error(py, "StateError", "The reader is closed"));
            }
            if let Some(batch) = stream.receive(py)? {
                self.pending = batch.into_iter();
            }
            self.pending.next()
        };
        row.map(|row| self.row_type.bind(py).call1(stream.convert_row(py, row)?))
            .transpose()
    }
}

#[pymethods]
impl ApiRowIter {
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }
    fn __next__<'py>(&mut self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyAny>>> {
        let result = self.next_row(py);
        if !matches!(result, Ok(Some(_))) {
            self.close();
        }
        result
    }
    fn close(&mut self) {
        self.start = None;
        self.stream = None;
        self.pending = Vec::new().into_iter();
    }
}

#[pyclass(frozen, module = "crabxl_bindings._native")]
pub(crate) struct ApiWriter {
    writer: Mutex<Option<Writer>>,
    path: Option<PathBuf>,
}

impl ApiWriter {
    fn with<R>(
        &self,
        py: Python<'_>,
        work: impl FnOnce(&mut Writer) -> crabxl::Result<R>,
    ) -> PyResult<R> {
        let mut guard = self
            .writer
            .lock()
            .map_err(|_| pyo3::exceptions::PyRuntimeError::new_err("Writer lock was poisoned"))?;
        let writer = guard
            .as_mut()
            .ok_or_else(|| error(py, "StateError", "The writer is finished or closed"))?;
        work(writer).map_err(|e| raise(py, e, Phase::Edit))
    }
}

#[pymethods]
impl ApiWriter {
    #[staticmethod]
    #[pyo3(signature = (path, compression=None, temp_directory=None))]
    fn create(
        py: Python<'_>,
        path: Option<PathBuf>,
        compression: Option<u8>,
        temp_directory: Option<PathBuf>,
    ) -> PyResult<Self> {
        let mut options = WriteOptions::new();
        options.compression = compression;
        options.temp_directory = temp_directory;
        let writer = match &path {
            Some(path) => Writer::create(path, &options),
            None => Writer::new(&options),
        }
        .map_err(|e| raise(py, e, Phase::Edit))?;
        Ok(Self {
            writer: Mutex::new(Some(writer)),
            path,
        })
    }
    fn add_worksheet(&self, py: Python<'_>, name: &str) -> PyResult<()> {
        self.with(py, |writer| writer.add_worksheet(name).map(|_| ()))
    }
    #[pyo3(signature = (sheet, rows, style=None))]
    fn append_rows(
        &self,
        py: Python<'_>,
        sheet: &str,
        rows: &Bound<'_, PyAny>,
        style: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<()> {
        let style = style.map(style_from_python).transpose()?;
        let mut guard = self
            .writer
            .lock()
            .map_err(|_| pyo3::exceptions::PyRuntimeError::new_err("Writer lock was poisoned"))?;
        let writer = guard
            .as_mut()
            .ok_or_else(|| error(py, "StateError", "The writer is finished or closed"))?;
        let mut handle = writer
            .worksheet(sheet)
            .map_err(|e| raise(py, e, Phase::Edit))?;
        let mut converted = Converted::default();
        for row in rows.try_iter()? {
            let row = row?;
            if style.is_none()
                && (row.is_exact_instance_of::<PyList>() || row.is_exact_instance_of::<PyTuple>())
            {
                let mut failure = None;
                converted.clear();
                let written = handle.append_row_with(|cells| {
                    failure = None;
                    write_row(cells, &row, &mut failure, &mut converted)
                });
                if let Some(failure) = failure {
                    return Err(failure);
                }
                written.map_err(|e| raise(py, e, Phase::Edit))?;
                continue;
            }
            let cells = row_from_python(&row)?;
            match &style {
                Some(style) => handle.append_row_styled(cells, style),
                None => handle.append_row(cells),
            }
            .map_err(|e| raise(py, e, Phase::Edit))?;
        }
        Ok(())
    }
    fn skip_rows(&self, py: Python<'_>, sheet: &str, count: u32) -> PyResult<()> {
        self.with(py, |writer| writer.worksheet(sheet)?.skip_rows(count))
    }
    fn set_column_width(
        &self,
        py: Python<'_>,
        sheet: &str,
        columns: &str,
        width: f64,
    ) -> PyResult<()> {
        self.with(py, |writer| {
            writer
                .worksheet(sheet)?
                .set_column_width(Span::columns(columns)?, width)
        })
    }
    fn freeze_panes(&self, py: Python<'_>, sheet: &str, cell: &str) -> PyResult<()> {
        self.with(py, |writer| writer.worksheet(sheet)?.freeze_panes(cell))
    }
    fn merge(&self, py: Python<'_>, sheet: &str, range: &str) -> PyResult<()> {
        self.with(py, |writer| writer.worksheet(sheet)?.merge(range))
    }
    #[pyo3(signature = (sheet, kind, ranges, first, second=None, comparison=None, allow_blank=true, prompt=None, error_message=None))]
    #[allow(clippy::too_many_arguments)]
    fn add_validation(
        &self,
        py: Python<'_>,
        sheet: &str,
        kind: &str,
        ranges: Vec<String>,
        first: &Bound<'_, PyAny>,
        second: Option<&Bound<'_, PyAny>>,
        comparison: Option<&str>,
        allow_blank: bool,
        prompt: Option<(String, String)>,
        error_message: Option<(String, String)>,
    ) -> PyResult<()> {
        let rule = validation_from_python(
            kind,
            &ranges,
            first,
            second,
            comparison,
            allow_blank,
            prompt,
            error_message,
        )?;
        self.with(py, |writer| {
            writer.worksheet(sheet)?.add_data_validation(rule?)
        })
    }
    #[pyo3(signature = (sheet, ranges, kind, style, formula, second=None, comparison=None, stop_if_true=false))]
    #[allow(clippy::too_many_arguments)]
    fn add_conditional_format(
        &self,
        py: Python<'_>,
        sheet: &str,
        ranges: Vec<String>,
        kind: &str,
        style: &Bound<'_, PyAny>,
        formula: String,
        second: Option<String>,
        comparison: Option<&str>,
        stop_if_true: bool,
    ) -> PyResult<()> {
        let format = conditional_format_from_python(
            &ranges,
            kind,
            style,
            formula,
            second,
            comparison,
            stop_if_true,
        )?;
        self.with(py, |writer| {
            writer.worksheet(sheet)?.add_conditional_format(format?)
        })
    }
    fn finish(&self, py: Python<'_>) -> PyResult<()> {
        let writer = self
            .writer
            .lock()
            .map_err(|_| pyo3::exceptions::PyRuntimeError::new_err("Writer lock was poisoned"))?
            .take()
            .ok_or_else(|| error(py, "StateError", "The writer is finished or closed"))?;
        if self.path.is_none() {
            return Err(error(
                py,
                "StateError",
                "This writer has no path; use finish_bytes",
            ));
        }
        py.detach(|| writer.finish())
            .map_err(|e| raise(py, e, Phase::Edit))
    }
    fn finish_bytes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyBytes>> {
        let writer = self
            .writer
            .lock()
            .map_err(|_| pyo3::exceptions::PyRuntimeError::new_err("Writer lock was poisoned"))?
            .take()
            .ok_or_else(|| error(py, "StateError", "The writer is finished or closed"))?;
        let bytes = py
            .detach(|| writer.finish_into(Cursor::new(Vec::new())))
            .map_err(|e| raise(py, e, Phase::Edit))?;
        Ok(PyBytes::new(py, bytes.get_ref()))
    }
    /// Discard everything written so far.
    fn abort(&self) {
        if let Ok(mut guard) = self.writer.lock() {
            guard.take();
        }
    }
}
