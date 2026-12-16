"""Display settings for editable worksheets."""

from dataclasses import dataclass
from typing import Literal

type PanePosition = Literal["topLeft", "topRight", "bottomLeft", "bottomRight"]
"""The focused quadrant of a split view."""

type PaneState = Literal["split", "frozen", "frozenSplit"]
"""Whether the panes scroll independently or are frozen."""

type ViewMode = Literal["normal", "pageLayout", "pageBreakPreview"]
"""The worksheet's display mode."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Pane:
    """A split or frozen viewport; splits are row and column counts when frozen."""

    x_split: float | None = None
    y_split: float | None = None
    top_left_cell: str | None = None
    active_pane: PanePosition = "topLeft"
    state: PaneState = "split"


@dataclass(frozen=True, slots=True, kw_only=True)
class Selection:
    """The active cell and space-separated A1 ranges selected in a pane."""

    pane: PanePosition | None = None
    active_cell: str | None = "A1"
    active_cell_id: int | None = None
    ranges: str | None = "A1"


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetView:
    """Display settings for one workbook window. None leaves a setting unspecified."""

    window_protection: bool | None = None
    show_formulas: bool | None = None
    show_grid_lines: bool | None = None
    show_row_column_headers: bool | None = None
    show_zeros: bool | None = None
    right_to_left: bool | None = None
    tab_selected: bool | None = None
    show_ruler: bool | None = None
    show_outline_symbols: bool | None = None
    default_grid_color: bool | None = None
    show_white_space: bool | None = None
    mode: ViewMode | None = None
    top_left_cell: str | None = None
    color_id: int | None = None
    zoom_scale: int | None = None
    zoom_scale_normal: int | None = None
    zoom_scale_sheet_layout: int | None = None
    zoom_scale_page_layout: int | None = None
    zoom_to_fit: bool | None = None
    workbook_view_id: int = 0
    pane: Pane | None = None
    selections: tuple[Selection, ...] = (Selection(),)
