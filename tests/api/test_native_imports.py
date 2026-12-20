import subprocess
import sys

import pytest


def test_reader_skips_editable_workbook_imports() -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            r"""
import pickle
import sys
from typing import get_type_hints
from crabxl import Reader

assert not {'crabxl.workbook', 'crabxl.styles', 'crabxl._views'} & sys.modules.keys()
hints = get_type_hints(Reader.open)
from crabxl import workbook
for name, argument in [('Source', 'source'), ('Limits', 'limits'),
                       ('Numbers', 'numbers'), ('Dates', 'dates')]:
    alias = getattr(workbook, name)
    assert hints[argument] is alias
    assert pickle.loads(pickle.dumps(alias)) is alias
    assert pickle.loads(f'ccrabxl.workbook\n{name}\n.'.encode()) is alias
""",
        ],
        check=True,
    )


@pytest.mark.parametrize(
    "name",
    ["_features", "_values", "_views", "errors", "read", "styles", "workbook", "write"],
)
def test_previously_eager_submodules_load_on_demand(name: str) -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from types import ModuleType
import crabxl

name = sys.argv[1]
qualified = f'crabxl.{name}'
assert name in dir(crabxl)
assert name not in crabxl.__all__
assert qualified not in sys.modules
if name == 'styles':
    assert crabxl.styles.Font(bold=True).bold
module = getattr(crabxl, name)
assert isinstance(module, ModuleType)
assert module.__name__ == qualified
assert module is vars(crabxl)[name] is sys.modules[qualified]
""",
            name,
        ],
        check=True,
    )


def test_public_exports_load_on_demand() -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import crabxl

assert 'dataclasses' not in sys.modules
assert 'crabxl._features' not in sys.modules
assert set(crabxl.__all__) <= set(dir(crabxl))
from crabxl import Reader, Writer
assert 'crabxl._features' not in sys.modules

import pickle
from dataclasses import FrozenInstanceError
from typing import get_type_hints
from crabxl import Table, Workbook
from crabxl._features import Table as OriginalTable

assert Table is OriginalTable
assert get_type_hints(Workbook.calculate)['return'] is crabxl.CalcStats
table = Table('Examples', 'A1:B3')
assert pickle.loads(pickle.dumps(table)) == table
assert repr(table).startswith("Table(name='Examples', ref='A1:B3', ")
try:
    table.name = 'Other'
except FrozenInstanceError:
    pass
else:
    raise AssertionError('public Table is no longer frozen')

namespace = {}
exec('from crabxl import *', namespace)
assert all(namespace[name] is getattr(crabxl, name) for name in crabxl.__all__)
""",
        ],
        check=True,
    )
