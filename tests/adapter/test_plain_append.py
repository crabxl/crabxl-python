"""Native conversion of plain appended rows matches the Python conversion."""

import subprocess
import sys
import textwrap
from datetime import date, datetime, time, timedelta, timezone

import crabxl_openpyxl as crabxl
import pytest
from crabxl_openpyxl.cell import WriteOnlyCell
from crabxl_openpyxl.utils.exceptions import IllegalCharacterError

ROW = [
    None,
    True,
    7,
    1.5,
    "text",
    "=SUM(A1:B1)",
    "#N/A",
    "x" * 32767,
    datetime(2024, 5, 6, 7, 8, 9, 123000),
    date(2024, 5, 6),
    time(1, 2, 3),
    timedelta(days=2, seconds=5),
]


def _saved(tmp_path, name, write_only, rows):
    book = crabxl.Workbook(write_only=write_only)
    sheet = book.create_sheet("Data") if write_only else book.active
    for row in rows:
        sheet.append(row)
    path = tmp_path / f"{name}.xlsx"
    book.save(path)
    loaded = crabxl.load_workbook(path)
    sheet = loaded.worksheets[0]
    return [
        [(cell.value, cell.number_format, cell.data_type) for cell in row]
        for row in sheet.iter_rows()
    ]


@pytest.mark.parametrize("write_only", [False, True])
def test_plain_rows_save_like_the_python_path(tmp_path, write_only):
    # A generator is not a plain list or tuple, so it takes the Python path.
    expected = _saved(tmp_path, "python", write_only, [iter(ROW), iter(ROW)])
    assert _saved(tmp_path, "native", write_only, [ROW, tuple(ROW)]) == expected


@pytest.mark.parametrize("write_only", [False, True])
@pytest.mark.parametrize(
    ("value", "error"),
    [
        ("bad\x01text", IllegalCharacterError),
        (datetime(2024, 1, 1, tzinfo=timezone.utc), TypeError),
        (object(), ValueError),
    ],
)
def test_plain_rows_keep_python_errors(write_only, value, error):
    book = crabxl.Workbook(write_only=write_only)
    sheet = book.create_sheet("Data") if write_only else book.active
    with pytest.raises(error):
        sheet.append([1, value])


def test_loaded_sheet_appends_without_loading_and_reads_back(tmp_path):
    source = tmp_path / "source.xlsx"
    book = crabxl.Workbook()
    book.active.title = "Data"
    for index in range(5):
        book.active.append([index, f"row {index}"])
    book.save(source)

    loaded = crabxl.load_workbook(source)
    sheet = loaded["Data"]
    sheet["B2"] = "changed"
    sheet.append([5, "row 5", date(2024, 1, 2)])
    assert sheet._native is None
    assert sheet.max_row == 6
    assert sheet["C6"].value == date(2024, 1, 2)
    sheet.append(iter([6]))
    target = tmp_path / "target.xlsx"
    loaded.save(target)
    values = [list(row) for row in crabxl.load_workbook(target)["Data"].values]
    assert values[1][1] == "changed"
    assert values[5] == [5, "row 5", datetime(2024, 1, 2)]
    assert values[6] == [6, None, None]


@pytest.mark.parametrize("write_only", [False, True])
def test_plain_rows_count_characters_not_bytes(tmp_path, write_only):
    text = "é" * 32767
    assert _saved(tmp_path, "wide", write_only, [[text]]) == [[(text, "General", "s")]]
    book = crabxl.Workbook(write_only=write_only)
    sheet = book.create_sheet("Data") if write_only else book.active
    with pytest.raises(ValueError, match="32,767"):
        sheet.append([text + "é"])


def test_write_only_plain_row_over_its_allowance_raises_and_keeps_its_row(tmp_path):
    book = crabxl.Workbook(write_only=True, max_memory_bytes=65536)
    sheet = book.create_sheet("Data")
    sheet.append([1])
    with pytest.raises(MemoryError):
        sheet.append(["x" * 32767] * 3)
    cell = WriteOnlyCell(sheet, value=2.5)
    cell.number_format = "0.00"
    sheet.append([cell])
    sheet.append([3])
    path = tmp_path / "allowance.xlsx"
    book.save(path)
    loaded = crabxl.load_workbook(path).worksheets[0]
    # The rejected row leaves its index free for the next row.
    assert list(loaded.values) == [(1,), (2.5,), (3,)]
    assert loaded["A2"].number_format == "0.00"


@pytest.mark.skipif(sys.platform == "win32", reason="needs RLIMIT_FSIZE")
def test_write_only_plain_rows_keep_spool_errors(tmp_path):
    script = textwrap.dedent(
        f"""
        import os, resource, signal
        import crabxl_openpyxl as crabxl
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        book = crabxl.Workbook(write_only=True)
        sheet = book.create_sheet("Data")
        resource.setrlimit(resource.RLIMIT_FSIZE, (8192, resource.RLIM_INFINITY))
        text = os.urandom(16383).hex()
        try:
            for _ in range(200):
                sheet.append([text] * 10)
            book.save({str(tmp_path / "out.xlsx")!r})
        except Exception as error:
            print(type(error).__name__, error)
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    # The spool's own I/O error, not a later "Writer is aborted or failed".
    assert result.stdout.startswith("OSError Cannot spool worksheet row")


def test_appended_rows_read_back_in_full_mode(tmp_path):
    book = crabxl.Workbook()
    sheet = book.active
    sheet.append([1, "a", 2.5])
    sheet.append((2, "b", None))
    assert [[cell.value for cell in row] for row in sheet.iter_rows()] == [
        [1, "a", 2.5],
        [2, "b", None],
    ]
    path = tmp_path / "full.xlsx"
    book.save(path)
    loaded = crabxl.load_workbook(path)
    loaded.active.append([3, "c", True])
    assert list(loaded.active.values) == [(1, "a", 2.5), (2, "b", None), (3, "c", True)]
    added = loaded.create_sheet("Added")
    added.append(["x", None, "z"])
    added.append([20])
    assert added["C1"].value == "z"
    assert list(added.values) == [("x", None, "z"), (20, None, None)]
