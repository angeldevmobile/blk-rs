"""blk: Blake's engine from Python. Written in Rust, runs on your computer, never changes your files.

    import blk

    sales = blk.open("sales_october.xlsx")
    sales.clean("Customer", trim=True, case="title")
    sales.where("Amount > 1000")
    check = blk.compare(sales, "invoices_october.xlsx", keys=["Order no."])
    print(check)
    df = sales.to_pandas()
"""

from __future__ import annotations

import itertools
import os
import tempfile
from typing import Any, Optional, Sequence, Union

from ._engine import engine, find_blk
from ._errors import BlkError, BlkNotFound, NoPro
from ._report import Report
from ._sheet import Comparison, Repeated, Sheet, Summary

_handoff: Optional[tempfile.TemporaryDirectory] = None
_handoffs = itertools.count(1)

__all__ = [
    "open", "read_csv", "new", "from_pandas", "compare", "repeat", "query", "save", "show", "version",
    "Sheet", "Comparison", "Repeated", "Summary", "Report", "BlkError", "BlkNotFound", "NoPro", "find_blk",
]
__version__ = "0.1.1"

PathLike = Union[str, "os.PathLike[str]"]


def open(path: PathLike) -> Sheet:  # noqa: A001 - same name as Blake's "Open"
    """Opens an Excel, CSV or TXT file with Blake's reading: dates, amounts and separators."""
    return Sheet(engine().call("open", path=os.fspath(path)))


def read_csv(
    path: PathLike,
    sep: Optional[str] = None,
    decimal: Optional[str] = None,
    date_format: Optional[str] = None,
    encoding: Optional[str] = None,
    name: Optional[str] = None,
) -> Sheet:
    """Fast reading of a clean CSV whose format you know, like pandas.read_csv.

    It skips Blake's checks, so it reads millions of rows in a fraction of a second. For files
    from other systems, with mixed formats or messy cells, use open(). Left out, `sep`,
    `decimal` and the date format are guessed from the first rows. `date_format` uses
    strftime codes, e.g. "%d/%m/%Y".
    """
    return Sheet(
        engine().call(
            "read_csv", path=os.fspath(path), sep=sep, decimal=decimal, date_format=date_format, encoding=encoding, name=name
        )
    )


def new(columns: Sequence[str], name: Optional[str] = None) -> Sheet:
    """A sheet from scratch, to fill with append()."""
    return Sheet(engine().call("new", columns=list(columns), name=name))


def from_pandas(frame: Any, name: Optional[str] = None) -> Sheet:
    """A sheet with the rows of a pandas DataFrame."""
    global _handoff
    if _handoff is None:
        _handoff = tempfile.TemporaryDirectory(prefix="blk-")
    path = os.path.join(_handoff.name, f"frame-{next(_handoffs)}.csv")
    frame.to_csv(path, index=False)
    return Sheet(engine().call("open", path=path, name=name or "pandas"))


def compare(
    a: Union[Sheet, PathLike],
    b: Union[Sheet, PathLike],
    keys: Optional[Sequence[str]] = None,
    amount: Optional[str] = None,
    date: Optional[str] = None,
    tolerance: float = 0,
    days: int = 0,
) -> Comparison:
    """Compares two sources like Blake: matches, differences, only in A and only in B.

    Left out, the key, amount and date columns are guessed as in Blake.
    """
    first = a if isinstance(a, Sheet) else open(a)
    second: Any = b._id if isinstance(b, Sheet) else os.fspath(b)
    info = engine().call(
        "compare",
        a=first._id,
        b=second,
        keys=list(keys) if keys else None,
        amount=amount,
        date=date,
        tolerance=tolerance or None,
        days=days or None,
    )
    return Comparison(info)


def repeat(steps: PathLike, a: PathLike, b: Optional[PathLike] = None) -> Repeated:
    """Repeats the steps saved in a .blk with new files, like «Repetir pasos» in Blake."""
    return Repeated(engine().call("repeat", steps=os.fspath(steps), a=os.fspath(a), b=os.fspath(b) if b else None))


def query(sql: str, name: Optional[str] = None, **tables: Union[Sheet, PathLike]) -> Sheet:
    """Runs SQL over sheets or files: query("SELECT ... FROM orders", orders=sheet)."""
    ids = {}
    for table, value in tables.items():
        ids[table] = (value if isinstance(value, Sheet) else open(value))._id
    return Sheet(engine().call("sql", sql=sql, tables=ids, name=name))


def save(path: PathLike, sheets: Sequence[Sheet], names: Optional[Sequence[str]] = None) -> str:
    """Saves several sheets in one Excel (one tab each) or one .blk."""
    return engine().call("save_many", sheets=[s._id for s in sheets], names=list(names) if names else None, path=os.fspath(path))["path"]


def show(sheet: Sheet, path: Optional[PathLike] = None) -> str:
    """Opens the sheet in Blake, like df.plot() but in Blake. Returns the .blk it saved."""
    return sheet.show(path)


def version() -> str:
    """The version of blk (the engine that comes with Blake)."""
    return engine().call("version")["version"]
