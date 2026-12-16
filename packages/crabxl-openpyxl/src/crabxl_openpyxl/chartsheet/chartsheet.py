"""A workbook tab containing charts and no worksheet cells."""

from ..drawing.spreadsheet_drawing import AbsoluteAnchor
from ..workbook.child import avoid_duplicate_name
from ..worksheet.drawing import Drawing
from ..worksheet.header_footer import HeaderFooter
from ..worksheet.page import PageMargins, PrintPageSetup
from ..worksheet.worksheet import Worksheet
from ..xml.constants import SHEET_MAIN_NS
from ..xml.functions import Element, fromstring, localname, tostring
from .custom import CustomChartsheetViews
from .properties import ChartsheetProperties
from .protection import ChartsheetProtection
from .publish import WebPublishItems
from .relation import DrawingHF as DrawingHF
from .relation import SheetBackgroundPicture as SheetBackgroundPicture
from .views import ChartsheetViewList

_PROPERTIES = {
    "sheetPr": ChartsheetProperties,
    "sheetViews": ChartsheetViewList,
    "sheetProtection": ChartsheetProtection,
    "customSheetViews": CustomChartsheetViews,
    "pageMargins": PageMargins,
    "pageSetup": PrintPageSetup,
    "headerFooter": HeaderFooter,
    "webPublishItems": WebPublishItems,
}
_RELATIONS = {
    "drawing": Drawing,
    "drawingHF": DrawingHF,
    "picture": SheetBackgroundPicture,
}
_XML_TYPES = {**_PROPERTIES, **_RELATIONS}
_CHARTSHEET_XML_ORDER = (
    "sheetPr",
    "sheetViews",
    "sheetProtection",
    "customSheetViews",
    "pageMargins",
    "pageSetup",
    "headerFooter",
    "drawing",
    "legacyDrawing",
    "legacyDrawingHF",
    "drawingHF",
    "picture",
    "webPublishItems",
    "extLst",
)


def _merge_property(original, replacement, value):
    """Retain unmodelled XML while replacing the descriptor's owned fields."""
    from copy import deepcopy

    from ..styles.colors import Color

    if original is None:
        return replacement
    result = deepcopy(original)
    attributes = getattr(value, "__attrs__", tuple(replacement.attrib))
    if isinstance(value, Color):
        attributes = ("rgb", "indexed", "auto", "theme", "tint")
    for name in list(result.attrib):
        if name.rsplit("}", 1)[-1] in attributes:
            del result.attrib[name]
    result.attrib.update(replacement.attrib)
    result.text = replacement.text
    for name in getattr(value, "__elements__", ()):
        old = [
            child
            for child in result
            if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1] == name
        ]
        new = [
            child
            for child in replacement
            if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1] == name
        ]
        position = list(result).index(old[0]) if old else len(result)
        for child in old:
            result.remove(child)
        values = getattr(value, name, None)
        values = values if isinstance(values, (list, tuple)) else [values]
        for index, child in enumerate(new):
            merged = _merge_property(
                old[index] if index < len(old) else None,
                child,
                values[index] if index < len(values) else None,
            )
            result.insert(position + index, merged)
    return result


def _chartsheet_property(name):
    def get(self):
        return self._properties()["values"][name]

    def set(self, value):
        if value is None:
            if name in ("sheetViews", "headerFooter"):
                raise TypeError(f"{name} cannot be None")
        elif not isinstance(value, _XML_TYPES[name]):
            raise TypeError(f"Expected {_XML_TYPES[name].__name__}")
        self._properties()["values"][name] = value

    return property(get, set)


class Chartsheet(Worksheet):
    """A chart-only workbook tab."""

    __slots__ = ()

    tagname = "chartsheet"
    idx_base = 0
    namespace = None
    __attrs__ = ()
    __elements__ = (
        "sheetPr",
        "sheetViews",
        "sheetProtection",
        "customSheetViews",
        "pageMargins",
        "pageSetup",
        "headerFooter",
        "drawing",
        "drawingHF",
        "picture",
        "webPublishItems",
    )
    mime_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.chartsheet+xml"
    )

    def __init__(
        self,
        sheetPr=None,
        sheetViews=None,
        sheetProtection=None,
        customSheetViews=None,
        pageMargins=None,
        pageSetup=None,
        headerFooter=None,
        drawing=None,
        drawingHF=None,
        picture=None,
        webPublishItems=None,
        extLst=None,
        parent=None,
        title="",
        sheet_state="visible",
        *,
        _existing=False,
        _native=None,
    ):
        if _existing or _native is not None:
            super().__init__(parent, title, _existing=_existing, _native=_native)
            return
        self.parent = parent
        self._existing, self._native = False, None
        self._title = ""
        self.title = title or "Chart"
        self._charts = []
        self._chartsheet_state = {
            "values": dict.fromkeys(_XML_TYPES),
            "sheet_state": "visible",
        }
        self.sheetPr = sheetPr
        self.sheetViews = ChartsheetViewList() if sheetViews is None else sheetViews
        self.sheetProtection = sheetProtection
        self.customSheetViews = customSheetViews
        self.pageMargins = pageMargins
        self.pageSetup = pageSetup
        self.headerFooter = HeaderFooter() if headerFooter is None else headerFooter
        self.drawing = Drawing("rId1")
        self.drawingHF = drawingHF
        self.picture = picture
        self.webPublishItems = webPublishItems
        self.sheet_state = sheet_state

    @classmethod
    def from_tree(cls, node):
        return cls(
            **{
                tag: _XML_TYPES[tag].from_tree(child)
                for child in node
                if (tag := localname(child)) in _XML_TYPES
            }
        )

    def to_tree(self):
        root = Element(self.tagname, xmlns=SHEET_MAIN_NS)
        for tag in self.__elements__:
            value = getattr(self, tag)
            if value is not None and (tag != "headerFooter" or value):
                root.append(value.to_tree(tag))
        return root

    @property
    def sheet_state(self):
        state = getattr(self, "_chartsheet_state", {})
        if "sheet_state" in state:
            return state["sheet_state"]
        return super().sheet_state

    @Worksheet.title.setter
    def title(self, title):
        if self._native is not None or self._existing:
            Worksheet.title.fset(self, title)
        elif self.parent is not None:
            self._validate_title(title)
            if title != self._title:
                self._title = avoid_duplicate_name(self.parent.sheetnames, title)

    @sheet_state.setter
    def sheet_state(self, state):
        if state not in ("visible", "hidden", "veryHidden"):
            raise ValueError("Invalid sheet state")
        state_cache = getattr(self, "_chartsheet_state", {})
        if "sheet_state" in state_cache:
            state_cache["sheet_state"] = state
        else:
            Worksheet.sheet_state.fset(self, state)

    @property
    def path(self):
        # openpyxl numbers chartsheet parts in tab order when it saves.
        return f"/xl/chartsheets/sheet{self.parent.chartsheets.index(self) + 1}.xml"

    sheetPr = _chartsheet_property("sheetPr")
    sheetViews = _chartsheet_property("sheetViews")
    sheetProtection = _chartsheet_property("sheetProtection")
    customSheetViews = _chartsheet_property("customSheetViews")
    pageMargins = _chartsheet_property("pageMargins")
    pageSetup = _chartsheet_property("pageSetup")
    headerFooter = _chartsheet_property("headerFooter")
    HeaderFooter = headerFooter
    drawing = _chartsheet_property("drawing")
    drawingHF = _chartsheet_property("drawingHF")
    picture = _chartsheet_property("picture")
    extLst = None
    webPublishItems = _chartsheet_property("webPublishItems")
    page_margins = pageMargins
    page_setup = pageSetup
    views = sheetViews

    @property
    def sheet_view(self):
        return self.sheetViews.sheetView[0]

    def _properties(self):
        state = getattr(self, "_chartsheet_state", None)
        if state is not None:
            return state
        from crabxl_bindings._native import (
            reader_chartsheet_read,
            sheet_chartsheet_read,
        )

        self.parent._check_open()
        if self.parent.write_only:
            xml = b""
        elif self.parent.read_only:
            xml = bytes(reader_chartsheet_read(self.parent._reader, self.title))
        else:
            xml = bytes(sheet_chartsheet_read(self._feature_handle()))
        root = fromstring(
            xml
            or b'<chartsheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0" zoomToFit="1"/></sheetViews></chartsheet>'
        )
        values = {}
        for tag, cls in _XML_TYPES.items():
            element = root.find("{*}" + tag)
            values[tag] = cls.from_tree(element) if element is not None else None
        if values["sheetViews"] is None:
            values["sheetViews"] = ChartsheetViewList()
        if values["headerFooter"] is None:
            values["headerFooter"] = HeaderFooter()
        if values["drawing"] is None:
            values["drawing"] = Drawing("rId1")
        self._chartsheet_state = state = {
            "root": root,
            "values": values,
            "serialized": {
                tag: tostring(value.to_tree(tag))
                for tag, value in values.items()
                if tag != "drawing" and value is not None
            },
        }
        state["previous"] = self._chartsheet_xml()
        return state

    def _chartsheet_xml(self):
        from copy import deepcopy

        state = getattr(self, "_chartsheet_state", None)
        if state is None:
            return None
        saved_tags = tuple(tag for tag in self.__elements__ if tag != "drawing")
        root = deepcopy(state["root"])
        for child in list(root):
            if (
                isinstance(child.tag, str)
                and child.tag.rsplit("}", 1)[-1] in saved_tags
            ):
                root.remove(child)
        for tag in saved_tags:
            value = state["values"][tag]
            original = state["root"].find("{*}" + tag)
            serialized = tostring(value.to_tree(tag)) if value is not None else None
            if serialized == state["serialized"].get(tag):
                element = deepcopy(original) if original is not None else None
            elif value is not None and (tag != "headerFooter" or value):
                element = _merge_property(original, value.to_tree(tag), value)
            else:
                element = None
            if element is not None:
                root.append(element)
        order = {tag: index for index, tag in enumerate(_CHARTSHEET_XML_ORDER)}
        root[:] = sorted(
            root,
            key=lambda child: order.get(
                localname(child) if isinstance(child.tag, str) else None, len(order)
            ),
        )
        return tostring(root)

    def _flush_features(self):
        from crabxl_bindings._native import sheet_chartsheet_write

        state = getattr(self, "_chartsheet_state", None)
        if state is not None:
            xml = self._chartsheet_xml()
            if xml != state["previous"]:
                sheet_chartsheet_write(self._feature_handle(), xml)
                state["previous"] = xml
        super()._flush_features()

    @property
    def oddHeader(self):
        return self.headerFooter.oddHeader

    @oddHeader.setter
    def oddHeader(self, value):
        self.headerFooter.oddHeader = value

    @property
    def oddFooter(self):
        return self.headerFooter.oddFooter

    @oddFooter.setter
    def oddFooter(self, value):
        self.headerFooter.oddFooter = value

    @property
    def evenHeader(self):
        return self.headerFooter.evenHeader

    @evenHeader.setter
    def evenHeader(self, value):
        self.headerFooter.evenHeader = value

    @property
    def evenFooter(self):
        return self.headerFooter.evenFooter

    @evenFooter.setter
    def evenFooter(self, value):
        self.headerFooter.evenFooter = value

    @property
    def firstHeader(self):
        return self.headerFooter.firstHeader

    @firstHeader.setter
    def firstHeader(self, value):
        self.headerFooter.firstHeader = value

    @property
    def firstFooter(self):
        return self.headerFooter.firstFooter

    @firstFooter.setter
    def firstFooter(self, value):
        self.headerFooter.firstFooter = value

    def add_chart(self, chart):
        if "sheet_state" in getattr(self, "_chartsheet_state", {}):
            chart.anchor = AbsoluteAnchor()
            self._charts.append(chart)
        else:
            super().add_chart(chart, AbsoluteAnchor())

    def cell(self, *args, **kwargs):
        raise TypeError("Chartsheets do not contain cells")

    __getitem__ = __setitem__ = __delitem__ = append = iter_rows = iter_cols = cell
