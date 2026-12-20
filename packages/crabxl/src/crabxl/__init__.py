"""CrabXL: read, write and edit Excel XLSX files.

Three entry points cover the three ways of working with a file:

* :class:`Workbook` creates a workbook, or opens one to change and save it.
* :class:`Reader` reads large files row by row in bounded memory.
* :class:`Writer` writes large files row by row in bounded memory.

The openpyxl interface is the package crabxl-openpyxl; install
``crabxl[openpyxl]`` to import it as :mod:`crabxl.openpyxl`.
"""

from importlib import import_module as _import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import (
        _features as _features,
    )
    from . import (
        _values as _values,
    )
    from . import (
        _views as _views,
    )
    from . import (
        errors as errors,
    )
    from . import (
        read as read,
    )
    from . import (
        styles as styles,
    )
    from . import (
        workbook as workbook,
    )
    from . import (
        write as write,
    )
    from ._features import (
        CalcStats,
        Chart,
        ChartKind,
        CommentMention,
        Comparison,
        ConditionalFormat,
        DataValidation,
        DefinedName,
        Hyperlink,
        Image,
        Margins,
        Note,
        Orientation,
        PageSetup,
        Person,
        PlacedChart,
        PlacedImage,
        Properties,
        Series,
        Table,
        ThreadedComment,
        ValidationValue,
    )
    from ._values import CellInput, ErrorValue, Formula, RichText, TextRun, Value
    from ._views import Pane, PanePosition, PaneState, Selection, SheetView, ViewMode
    from .errors import (
        ConversionError,
        CrabXLError,
        FileFormatError,
        InvalidInputError,
        LimitExceededError,
        MemoryLimitError,
        NotFoundError,
        StateError,
        UnsupportedError,
    )
    from .read import Reader, Row, WorksheetReader, WorksheetReaders
    from .styles import (
        Alignment,
        Border,
        Color,
        Fill,
        Font,
        PartialStyle,
        Protection,
        Side,
        Style,
    )
    from .workbook import (
        Charts,
        ColumnSpan,
        ConditionalFormats,
        Dates,
        DefinedNames,
        Images,
        Limits,
        Merges,
        Numbers,
        Range,
        RowSpan,
        Source,
        Tables,
        Target,
        Validations,
        Visibility,
        Workbook,
        Worksheet,
        Worksheets,
    )
    from .write import (
        AddOnly,
        ColumnSpanWriter,
        WorksheetWriter,
        WorksheetWriters,
        Writer,
    )

_EXPORTS = {
    name: module
    for module, names in {
        "._features": (
            "CalcStats",
            "Chart",
            "ChartKind",
            "CommentMention",
            "Comparison",
            "ConditionalFormat",
            "DataValidation",
            "DefinedName",
            "Hyperlink",
            "Image",
            "Margins",
            "Note",
            "Orientation",
            "PageSetup",
            "Person",
            "PlacedChart",
            "PlacedImage",
            "Properties",
            "Series",
            "Table",
            "ThreadedComment",
            "ValidationValue",
        ),
        "._values": (
            "CellInput",
            "ErrorValue",
            "Formula",
            "RichText",
            "TextRun",
            "Value",
        ),
        "._views": (
            "Pane",
            "PanePosition",
            "PaneState",
            "Selection",
            "SheetView",
            "ViewMode",
        ),
        ".errors": (
            "ConversionError",
            "CrabXLError",
            "FileFormatError",
            "InvalidInputError",
            "LimitExceededError",
            "MemoryLimitError",
            "NotFoundError",
            "StateError",
            "UnsupportedError",
        ),
        ".read": (
            "Reader",
            "Row",
            "WorksheetReader",
            "WorksheetReaders",
        ),
        ".styles": (
            "Alignment",
            "Border",
            "Color",
            "Fill",
            "Font",
            "PartialStyle",
            "Protection",
            "Side",
            "Style",
        ),
        ".workbook": (
            "Charts",
            "ColumnSpan",
            "ConditionalFormats",
            "Dates",
            "DefinedNames",
            "Images",
            "Limits",
            "Merges",
            "Numbers",
            "Range",
            "RowSpan",
            "Source",
            "Tables",
            "Target",
            "Validations",
            "Visibility",
            "Workbook",
            "Worksheet",
            "Worksheets",
        ),
        ".write": (
            "AddOnly",
            "ColumnSpanWriter",
            "WorksheetWriter",
            "WorksheetWriters",
            "Writer",
        ),
    }.items()
    for name in names
}


_SUBMODULES = {
    "_features",
    "_values",
    "_views",
    "errors",
    "read",
    "styles",
    "workbook",
    "write",
}


def __getattr__(name: str) -> object:
    if name in _SUBMODULES:
        value = _import_module(f".{name}", __name__)
    elif (module := _EXPORTS.get(name)) is not None:
        value = getattr(_import_module(module, __name__), name)
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__) | _SUBMODULES)


__version__ = "0.6.0"

__all__ = [
    "AddOnly",
    "Alignment",
    "Border",
    "CalcStats",
    "CellInput",
    "Chart",
    "ChartKind",
    "Charts",
    "Color",
    "ColumnSpan",
    "ColumnSpanWriter",
    "CommentMention",
    "Comparison",
    "ConditionalFormat",
    "ConditionalFormats",
    "ConversionError",
    "CrabXLError",
    "DataValidation",
    "Dates",
    "DefinedName",
    "DefinedNames",
    "ErrorValue",
    "FileFormatError",
    "Fill",
    "Font",
    "Formula",
    "Hyperlink",
    "Image",
    "Images",
    "InvalidInputError",
    "LimitExceededError",
    "Limits",
    "Margins",
    "MemoryLimitError",
    "Merges",
    "Note",
    "NotFoundError",
    "Numbers",
    "Orientation",
    "PageSetup",
    "Pane",
    "PanePosition",
    "PaneState",
    "PartialStyle",
    "Person",
    "PlacedChart",
    "PlacedImage",
    "Properties",
    "Protection",
    "Range",
    "Reader",
    "RichText",
    "Row",
    "RowSpan",
    "Selection",
    "Series",
    "SheetView",
    "Side",
    "Source",
    "StateError",
    "Style",
    "Table",
    "Tables",
    "Target",
    "TextRun",
    "ThreadedComment",
    "UnsupportedError",
    "Validations",
    "ValidationValue",
    "Value",
    "ViewMode",
    "Visibility",
    "Workbook",
    "Worksheet",
    "WorksheetReader",
    "WorksheetReaders",
    "Worksheets",
    "WorksheetWriter",
    "WorksheetWriters",
    "Writer",
]
