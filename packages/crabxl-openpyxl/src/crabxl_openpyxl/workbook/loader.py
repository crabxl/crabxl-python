"""Source-backed workbook loading and mode selection."""

from os import environ
from os.path import splitext
from pathlib import Path

from crabxl_bindings._native import (
    NativeEditor,
    NativeReader,
    resolve_model_budget,
)

from ..utils.exceptions import InvalidFileException
from ..worksheet.worksheet import Worksheet
from .workbook import Workbook

_SUPPORTED_FORMATS = (".xlsx", ".xlsm", ".xltx", ".xltm")


def _validate_suffix(filename):
    suffix = splitext(filename)[-1].lower()
    if suffix in _SUPPORTED_FORMATS:
        return
    if suffix == ".xls":
        message = (
            "openpyxl does not support the old .xls file format, "
            "please use xlrd to read this file, or convert it to "
            "the more recent .xlsx file format."
        )
    elif suffix == ".xlsb":
        message = (
            "openpyxl does not support binary format .xlsb, "
            "please convert this file to .xlsx format if you want "
            "to open it with openpyxl"
        )
    else:
        message = (
            f"openpyxl does not support {suffix} file format, "
            "please check you can open it with Excel first. "
            f"Supported formats are: {','.join(_SUPPORTED_FORMATS)}"
        )
    raise InvalidFileException(message)


def load_workbook(
    filename,
    read_only=False,
    keep_vba=False,
    data_only=False,
    keep_links=True,
    rich_text=False,
    *,
    max_memory_bytes=None,
    resource_options=None,
    limits=None,
):
    """Use openpyxl call names; unsupported modes fail rather than change semantics.

    ``limits`` is "default", "strict", "unlimited" or a ResourceLimits. Without
    it, the CRABXL_LIMITS environment variable picks the preset.
    """
    is_file_like = hasattr(filename, "read")
    if not is_file_like:
        _validate_suffix(filename)
    if (
        resource_options is not None
        or limits is not None
        or environ.get("CRABXL_LIMITS")
    ):
        from ..resources import ResourceOptions, _limits

        if resource_options is not None:
            if not isinstance(resource_options, ResourceOptions):
                raise TypeError("resource_options must be ResourceOptions or None")
            if limits is not None:
                raise TypeError("Pass limits or resource_options.limits, not both")
        elif (limits := _limits(limits)) is not None:
            resource_options = ResourceOptions(limits=limits)
    native_resources = (
        resource_options._native(max_memory_bytes, read_only=bool(read_only))
        if resource_options is not None
        else None
    )
    maximum = resolve_model_budget(max_memory_bytes, native_resources)
    workbook = Workbook(max_memory_bytes=maximum)
    try:
        if not is_file_like:
            path = Path(filename)
        else:
            if not callable(getattr(filename, "read", None)):
                raise TypeError("Expected a path or readable binary stream")
            from tempfile import TemporaryDirectory

            workbook._input_spool = TemporaryDirectory(prefix="crabxl-input-")
            path = Path(workbook._input_spool.name) / "workbook.xlsx"
            seekable = getattr(filename, "seekable", lambda: False)()
            if seekable:
                position = filename.tell()
                filename.seek(0)
            try:
                with path.open("wb") as target:
                    from shutil import copyfileobj

                    copyfileobj(filename, target, length=1024 * 1024)
            finally:
                if seekable:
                    filename.seek(position)
        workbook._reader = NativeReader(
            path,
            workbook._max_bytes,
            native_resources,
            editable=not read_only,
            data_only=bool(data_only),
            rich_text=bool(rich_text),
        )
        workbook.read_only = bool(read_only)
        workbook._editor = (
            None
            if read_only
            else NativeEditor(
                path,
                max_memory_bytes,
                native_resources,
                reader=workbook._reader,
            )
        )
        workbook._template, macro_enabled = workbook._reader.workbook_format()
        workbook._keep_vba = bool(keep_vba and macro_enabled)
        if workbook._editor is not None and macro_enabled and not workbook._keep_vba:
            workbook._editor.set_vba(False)
        if workbook._editor is not None and not keep_links:
            workbook._editor.remove_external_links(bool(data_only))
        workbook.data_only = data_only
        chartsheets = set(workbook._reader.chartsheet_names())
        if chartsheets:
            # Chartsheet pulls in the drawing and XML modules; most files have none.
            from ..chartsheet import Chartsheet
        if read_only:
            from ..optimized import ReadOnlyWorksheet

            workbook._sheets = [
                Chartsheet(parent=workbook, title=name, _existing=True)
                if name in chartsheets
                else ReadOnlyWorksheet(workbook, name)
                for name in workbook._reader.names()
            ]
        else:
            workbook._sheets = [
                (Chartsheet if name in chartsheets else Worksheet)(
                    parent=workbook, title=name, _existing=True
                )
                for name in workbook._reader.names()
            ]
        workbook._active = workbook._reader.active_view_index()
        workbook._book = None  # NativeReader owns the canonical loaded bank.
    except BaseException:
        workbook.close()
        raise
    return workbook
