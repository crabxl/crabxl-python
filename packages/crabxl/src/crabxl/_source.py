"""Source types and normalization shared by the native readers."""

from __future__ import annotations

import os
from collections.abc import Buffer
from typing import IO, Literal

type Source = str | os.PathLike[str] | Buffer | IO[bytes]
"""Where a workbook comes from: a path, the file's bytes (any bytes-like
object) or a binary file."""
type Limits = Literal["default", "strict", "unlimited"]
"""Input safety limits: ``"strict"`` for untrusted files, ``"unlimited"``
only for files you trust."""
type Numbers = Literal["float", "exact"]
"""How non-integer numbers read: ``"exact"`` returns :class:`decimal.Decimal`."""
type Dates = Literal["native", "serial"]
"""How dates and times read: ``"serial"`` returns serial numbers."""


def open_source(cls: type, source: Source) -> tuple[str | None, bytes | None]:
    if isinstance(source, (str, os.PathLike)):
        return os.fspath(source), None
    if isinstance(source, Buffer):
        return None, bytes(memoryview(source))
    if hasattr(source, "read"):
        return None, source.read()
    raise TypeError(
        f"{cls.__name__} opens a path, bytes or a binary file, not {type(source).__name__}"
    )
