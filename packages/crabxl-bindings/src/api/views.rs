use super::convert::error;
use crabxl::features::{Pane, PanePosition, PaneState, Selection, SheetView, SheetViews, ViewMode};
use crabxl::{Error, ErrorKind};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};

macro_rules! view_enum {
    ($parse:ident, $kind:ident, $($name:literal => $variant:ident),+ $(,)?) => {
        fn $parse(py: Python<'_>, value: &str) -> PyResult<$kind> {
            match value {
                $($name => Ok($kind::$variant),)+
                _ => Err(error(py, "InvalidInputError", &format!(
                    "Unknown {}: {value:?}", stringify!($kind)
                ))),
            }
        }
    };
}

view_enum!(pane_position, PanePosition,
    "topLeft" => TopLeft, "topRight" => TopRight,
    "bottomLeft" => BottomLeft, "bottomRight" => BottomRight,
);
view_enum!(pane_state, PaneState,
    "split" => Split, "frozen" => Frozen, "frozenSplit" => FrozenSplit,
);
view_enum!(view_mode, ViewMode,
    "normal" => Normal, "pageLayout" => PageLayout, "pageBreakPreview" => PageBreakPreview,
);

fn text_attribute(value: &Bound<'_, PyAny>, name: &str) -> PyResult<Option<Box<str>>> {
    Ok(value
        .getattr(name)?
        .extract::<Option<String>>()?
        .map(String::into_boxed_str))
}

fn pane_from_python(value: &Bound<'_, PyAny>) -> PyResult<Pane> {
    Ok(Pane {
        x_split: value.getattr("x_split")?.extract()?,
        y_split: value.getattr("y_split")?.extract()?,
        top_left_cell: text_attribute(value, "top_left_cell")?,
        active_pane: pane_position(
            value.py(),
            &value.getattr("active_pane")?.extract::<String>()?,
        )?,
        state: pane_state(value.py(), &value.getattr("state")?.extract::<String>()?)?,
    })
}

fn selection_from_python(value: &Bound<'_, PyAny>) -> PyResult<Selection> {
    let pane = value.getattr("pane")?.extract::<Option<String>>()?;
    Ok(Selection {
        pane: pane
            .as_deref()
            .map(|name| pane_position(value.py(), name))
            .transpose()?,
        active_cell: text_attribute(value, "active_cell")?,
        active_cell_id: value.getattr("active_cell_id")?.extract()?,
        ranges: text_attribute(value, "ranges")?,
    })
}

fn pane_to_python<'py>(module: &Bound<'py, PyModule>, pane: &Pane) -> PyResult<Bound<'py, PyAny>> {
    let kwargs = PyDict::new(module.py());
    kwargs.set_item("x_split", pane.x_split)?;
    kwargs.set_item("y_split", pane.y_split)?;
    kwargs.set_item("top_left_cell", pane.top_left_cell.as_deref())?;
    kwargs.set_item("active_pane", pane.active_pane.as_str())?;
    kwargs.set_item("state", pane.state.as_str())?;
    module.getattr("Pane")?.call((), Some(&kwargs))
}

fn selection_to_python<'py>(
    module: &Bound<'py, PyModule>,
    selection: &Selection,
) -> PyResult<Bound<'py, PyAny>> {
    let kwargs = PyDict::new(module.py());
    kwargs.set_item("pane", selection.pane.map(PanePosition::as_str))?;
    kwargs.set_item("active_cell", selection.active_cell.as_deref())?;
    kwargs.set_item("active_cell_id", selection.active_cell_id)?;
    kwargs.set_item("ranges", selection.ranges.as_deref())?;
    module.getattr("Selection")?.call((), Some(&kwargs))
}

macro_rules! view_fields {
    ($($field:ident),+ $(,)?) => {
        fn view_from_python(value: &Bound<'_, PyAny>) -> PyResult<SheetView> {
            let mode = value.getattr("mode")?.extract::<Option<String>>()?;
            let pane = value.getattr("pane")?.extract::<Option<Bound<'_, PyAny>>>()?;
            let selections = value.getattr("selections")?.extract::<Vec<Bound<'_, PyAny>>>()?;
            Ok(SheetView {
                $($field: value.getattr(stringify!($field))?.extract()?,)+
                mode: mode.as_deref().map(|name| view_mode(value.py(), name)).transpose()?,
                top_left_cell: text_attribute(value, "top_left_cell")?,
                pane: pane.as_ref().map(pane_from_python).transpose()?.map(Box::new),
                selections: selections.iter().map(selection_from_python).collect::<PyResult<_>>()?,
                ext_list: None,
            })
        }

        fn view_to_python<'py>(
            module: &Bound<'py, PyModule>,
            view: &SheetView,
        ) -> PyResult<Bound<'py, PyAny>> {
            let py = module.py();
            let kwargs = PyDict::new(py);
            $(kwargs.set_item(stringify!($field), view.$field)?;)+
            kwargs.set_item("mode", view.mode.map(ViewMode::as_str))?;
            kwargs.set_item("top_left_cell", view.top_left_cell.as_deref())?;
            kwargs.set_item("pane", view.pane.as_deref().map(|pane| pane_to_python(module, pane)).transpose()?)?;
            let selections = view.selections.iter()
                .map(|item| selection_to_python(module, item))
                .collect::<PyResult<Vec<_>>>()?;
            kwargs.set_item("selections", PyTuple::new(py, selections)?)?;
            module.getattr("SheetView")?.call((), Some(&kwargs))
        }
    };
}

view_fields!(
    window_protection,
    show_formulas,
    show_grid_lines,
    show_row_column_headers,
    show_zeros,
    right_to_left,
    tab_selected,
    show_ruler,
    show_outline_symbols,
    default_grid_color,
    show_white_space,
    color_id,
    zoom_scale,
    zoom_scale_normal,
    zoom_scale_sheet_layout,
    zoom_scale_page_layout,
    zoom_to_fit,
    workbook_view_id,
);

pub(super) fn from_python(views: &[Bound<'_, PyAny>]) -> PyResult<Vec<SheetView>> {
    views.iter().map(view_from_python).collect()
}

pub(super) fn to_python<'py>(py: Python<'py>, views: SheetViews) -> PyResult<Bound<'py, PyTuple>> {
    let module = py.import("crabxl._views")?;
    let records = views
        .views
        .iter()
        .map(|view| view_to_python(&module, view))
        .collect::<PyResult<Vec<_>>>()?;
    PyTuple::new(py, records)
}

pub(super) fn replace(
    sheet: &mut crabxl::Worksheet<'_>,
    mut views: Vec<SheetView>,
) -> crabxl::Result<()> {
    if views.is_empty() {
        views.push(SheetView::default());
    }
    let current = sheet.sheet_views()?;
    for view in &current.views {
        if let Some(extension) = &view.ext_list {
            let target = views
                .iter_mut()
                .find(|target| {
                    target.workbook_view_id == view.workbook_view_id && target.ext_list.is_none()
                })
                .ok_or_else(|| {
                    Error::new(
                        ErrorKind::Unsupported,
                        "Removing this view would discard its extension metadata",
                    )
                })?;
            target.ext_list = Some(extension.clone());
        }
    }
    let updated = SheetViews {
        views,
        ext_list: current.ext_list.clone(),
    };
    if updated == current {
        return Ok(());
    }
    sheet.set_sheet_views(updated)
}
