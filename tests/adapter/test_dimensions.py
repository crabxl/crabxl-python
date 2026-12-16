"""Dimension metadata projections use the workbook's canonical style catalog."""

import importlib
from copy import copy
from xml.etree.ElementTree import fromstring, tostring
from zipfile import ZipFile

import pytest


@pytest.mark.parametrize("flag", ["quotePrefix", "pivotButton"])
@pytest.mark.parametrize("kind", ["row", "column"])
def test_dimension_flag_false_omits_style(tmp_path, flag, kind):
    import crabxl_openpyxl as crabxl
    import openpyxl

    for engine in (openpyxl, crabxl):
        book = engine.Workbook()
        sheet = book.active
        dim = sheet.row_dimensions[1] if kind == "row" else sheet.column_dimensions["A"]
        setattr(dim, flag, False)
        assert not dim.has_style
        setattr(dim, flag, True)
        setattr(dim, flag, False)
        assert not dim.has_style
        output = tmp_path / "out.xlsx"
        book.save(output)
        book.close()
        with ZipFile(output) as archive:
            root = fromstring(archive.read("xl/worksheets/sheet1.xml"))
        element = root.find(".//{*}row" if kind == "row" else ".//{*}col")
        assert element is None or (
            "s" not in element.attrib and "style" not in element.attrib
        )


def test_explicit_and_implicit_dimension_style_zero(tmp_path):
    import crabxl_openpyxl as crabxl
    import openpyxl

    source = tmp_path / "in.xlsx"
    book = openpyxl.Workbook()
    book.active["A1"] = "first row"
    book.active["A2"] = "second row"
    book.save(source)
    with ZipFile(source) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    styles = "xl/styles.xml"
    root = fromstring(parts[styles])
    xf = root.find("{*}cellXfs")[0]
    xf.set("pivotButton", "1")
    xf.set("quotePrefix", "1")
    parts[styles] = tostring(root)
    worksheet = "xl/worksheets/sheet1.xml"
    root = fromstring(parts[worksheet])
    row = root.find(".//{*}row")
    row.set("s", "0")
    row.set("customFormat", "1")
    parts[worksheet] = tostring(root)
    with ZipFile(source, "w") as archive:
        for name, contents in parts.items():
            archive.writestr(name, contents)
    for engine in (openpyxl, crabxl):
        with_book = engine.load_workbook(source)
        try:
            explicit = with_book.active.row_dimensions[1]
            assert explicit.quotePrefix and explicit.pivotButton and explicit.has_style
            implicit = with_book.active.row_dimensions[2]
            assert not implicit.quotePrefix and not implicit.pivotButton
            implicit.quotePrefix = True
            assert implicit.quotePrefix and not implicit.pivotButton
        finally:
            with_book.close()


@pytest.mark.parametrize("mode", ["new", "loaded", "write_only"])
def test_dimension_style_flags_round_trip(tmp_path, mode):
    import crabxl_openpyxl as crabxl
    import openpyxl

    source = tmp_path / "source.xlsx"
    with_book = openpyxl.Workbook()
    with_book.active.row_dimensions[1].quotePrefix = True
    with_book.active.column_dimensions["B"].pivotButton = True
    with_book.save(source)
    with_book.close()
    book = (
        crabxl.load_workbook(source)
        if mode == "loaded"
        else crabxl.Workbook(write_only=mode == "write_only")
    )
    sheet = book.create_sheet() if mode == "write_only" else book.active
    row, column = sheet.row_dimensions[1], sheet.column_dimensions["B"]
    assert (row.quotePrefix, column.pivotButton) == ((mode == "loaded"),) * 2
    assert not row.pivotButton and not column.quotePrefix
    row.quotePrefix, row.pivotButton = False, True
    column.quotePrefix, column.pivotButton = True, False
    sheet.row_dimensions[2] = copy(row)
    sheet.append(["data", 1])
    sheet.append(["data", 2])
    target = tmp_path / "flags.xlsx"
    book.save(target)
    book.close()
    for engine in (openpyxl, crabxl):
        saved = engine.load_workbook(target)
        try:
            sheet = saved.active
            for index in (1, 2):
                assert not sheet.row_dimensions[index].quotePrefix
                assert sheet.row_dimensions[index].pivotButton
            assert sheet.column_dimensions["B"].quotePrefix
            assert not sheet.column_dimensions["B"].pivotButton
        finally:
            saved.close()


@pytest.mark.parametrize("loaded", [False, True])
@pytest.mark.parametrize("write_only", [False, True])
def test_dimension_metadata_matches_reference(tmp_path, loaded, write_only):
    if loaded and write_only:
        pytest.skip("Loaded workbooks cannot be write-only")
    snapshots = []
    for engine in ("openpyxl", "crabxl_openpyxl"):
        module = importlib.import_module(engine)
        dimensions = importlib.import_module(f"{engine}.worksheet.dimensions")
        styles = importlib.import_module(f"{engine}.styles")
        book = module.Workbook(write_only=write_only)
        sheet = book.create_sheet() if write_only else book.active
        path = tmp_path / f"{engine}.xlsx"
        if loaded:
            book.save(path)
            book.close()
            book = module.load_workbook(path)
            sheet = book.active
        column = dimensions.ColumnDimension(sheet, index="D", width=19)
        assert column.font.name == "Calibri"
        column.font = styles.Font(bold=True, color="FF0000")
        column.number_format = "0.00"
        column.reindex()
        row = dimensions.RowDimension(sheet, index=3, height=23, hidden=True)
        attributes = dict(column)
        xml_attributes = dict(column.to_tree().attrib)
        # IDs address different catalogs; the saved style is checked below.
        assert int(attributes.pop("style")) > 0
        assert int(xml_attributes.pop("style")) > 0
        snapshots.append((attributes, xml_attributes, dict(row)))
        sheet.column_dimensions["D"] = column
        sheet.row_dimensions[3] = row
        sheet.append([1])
        sheet.append([2])
        sheet.append([3])
        book.save(path)
        book.close()
        oracle = importlib.import_module("openpyxl").load_workbook(path)
        saved = oracle.active.column_dimensions["D"]
        assert saved.font.bold and saved.font.color.rgb == "00FF0000"
        assert saved.number_format == "0.00"
        assert saved.width == 19
        assert oracle.active.row_dimensions[3].height == 23
        oracle.close()
    assert snapshots[0] == snapshots[1]


def test_grouped_column_xml_matches_reference():
    snapshots = []
    for engine in ("openpyxl", "crabxl_openpyxl"):
        book = importlib.import_module(engine).Workbook()
        dimensions = book.active.column_dimensions
        assert dimensions.to_tree() is None
        dimensions.group("B", "E", outline_level=2, hidden=True)
        dimensions["G"].width = 0
        tree = dimensions.to_tree()
        snapshots.append(
            (tree.tag, [dict(item.attrib) for item in tree], dimensions.max_outline)
        )
        book.close()
    assert snapshots[0] == snapshots[1]


@pytest.mark.parametrize("row", [False, True])
def test_dimension_copy_is_independent(tmp_path, row):
    snapshots = []
    for engine in ("openpyxl", "crabxl_openpyxl"):
        module = importlib.import_module(engine)
        styles = importlib.import_module(f"{engine}.styles")
        book = module.Workbook()
        dimensions = (
            book.active.row_dimensions if row else book.active.column_dimensions
        )
        first, second = (1, 2) if row else ("A", "B")
        original = dimensions[first]
        blank = copy(original)
        assert not blank.has_style and blank.style_id == 0
        original.font = styles.Font(bold=True)
        original.number_format = "0.00"
        duplicate = copy(original)
        duplicate.font = styles.Font(italic=True)
        if not row:
            duplicate.min = duplicate.max = 2
        dimensions[second] = duplicate
        path = tmp_path / f"copy-{engine}.xlsx"
        book.save(path)
        book.close()
        oracle = importlib.import_module("openpyxl").load_workbook(path)
        saved = oracle.active.row_dimensions if row else oracle.active.column_dimensions
        snapshots.append(
            [
                (saved[key].font.bold, saved[key].font.italic, saved[key].number_format)
                for key in (first, second)
            ]
        )
        oracle.close()
    assert (
        snapshots[0] == snapshots[1] == [(True, False, "0.00"), (False, True, "0.00")]
    )
