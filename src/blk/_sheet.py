from __future__ import annotations

import builtins
import json
import math
import os
import tempfile
from datetime import date, datetime
from typing import Any, Iterable, Iterator, Optional, Sequence, Union

from ._engine import engine
from ._errors import BlkError
from ._report import Report, report

PathLike = Union[str, "os.PathLike[str]"]
CASES = ("upper", "lower", "title")
APPEND_CHUNK = 5000


def _cell(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        if value.hour == value.minute == value.second == value.microsecond == 0:
            return value.date().isoformat()
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    return None if text in ("NaT", "nan", "<NA>") else text


class Summary:
    """What a comparison found: `matches`, `differences`, `only_a`, `only_b`."""

    def __init__(self, data: dict) -> None:
        self.matches: int = data.get("matches", 0)
        self.differences: int = data.get("diffs", 0)
        self.only_a: int = data.get("onlyA", 0)
        self.only_b: int = data.get("onlyB", 0)
        self.repeated: int = data.get("repeated", 0)
        self.difference_total: Optional[str] = data.get("diffTotal")

    @property
    def diffs(self) -> int:
        return self.differences

    def __str__(self) -> str:
        return (
            f"{self.matches} matches · {self.differences} differences · "
            f"{self.only_a} only in A · {self.only_b} only in B"
        )

    __repr__ = __str__


class Sheet:
    """A table in Blake's engine. Changes stay in the engine until you save; your files never change."""

    def __init__(self, info: dict) -> None:
        self._id: int = info["sheet"]
        self._update(info)

    def _update(self, info: dict) -> "Sheet":
        self.name: str = info.get("name", "")
        self._rows = info.get("rows")
        self._columns: list[dict] = info.get("columns", [])
        return self

    def _call(self, op: str, **fields: Any) -> dict:
        return engine().call(op, sheet=self._id, **fields)

    def _refresh(self, count: bool = False) -> None:
        self._update(self._call("info", count=count))

    @property
    def columns(self) -> list[str]:
        """Column names, in order."""
        self._refresh()
        return [c["name"] for c in self._columns]

    @property
    def kinds(self) -> dict[str, str]:
        """How Blake read each column: text, number, money or date."""
        self._refresh()
        return {c["name"]: c["kind"] for c in self._columns}

    def __len__(self) -> int:
        self._refresh(count=True)
        return self._rows

    def __repr__(self) -> str:
        self._refresh(count=True)
        names = ", ".join(c["name"] for c in self._columns)
        return f"<blk.Sheet {self.name!r}: {self._rows} rows · {names}>"

    # Writing

    def append(self, row: Union[Sequence[Any], Iterable[Sequence[Any]]]) -> "Sheet":
        """Adds one row, or many. Rows are buffered in the engine, so loops are fast."""
        rows = list(row)
        if rows and not isinstance(rows[0], (list, tuple)):
            rows = [rows]
        for start in range(0, len(rows), APPEND_CHUNK):
            chunk = [[_cell(v) for v in r] for r in rows[start : start + APPEND_CHUNK]]
            self._call("append", rows=chunk)
        return self

    # Preparing (Blake's own cleaning steps, saved with the .blk)

    def clean(
        self,
        column: Optional[str] = None,
        *,
        trim: bool = False,
        case: Optional[str] = None,
        numbers: bool = False,
        symbols: bool = False,
        unify: bool = False,
        dates: bool = False,
        fill: Any = None,
        steps: Optional[list[dict]] = None,
    ) -> "Sheet":
        """Cleans a column like Blake does.

        trim: remove extra spaces · case: "upper", "lower" or "title" · numbers: text to number ·
        symbols: remove symbols · unify: same name written differently · dates: one date format ·
        fill: fill empty cells with a value, or "above" with the value above.
        """
        todo: list[dict] = list(steps or [])
        if column is not None:
            if trim:
                todo.append({"op": "trim", "column": column})
            if case is not None:
                if case not in CASES:
                    raise BlkError(f"case must be one of: {', '.join(CASES)}")
                todo.append({"op": "case", "column": column, "style": case})
            if numbers:
                todo.append({"op": "textToNumber", "column": column})
            if symbols:
                todo.append({"op": "removeSymbols", "column": column})
            if unify:
                todo.append({"op": "unifySpelling", "column": column})
            if dates:
                todo.append({"op": "unifyDates", "column": column})
            if fill is not None:
                how = {"from": "above"} if fill == "above" else {"from": "value", "value": _cell(fill)}
                todo.append({"op": "fillEmpty", "column": column, "fill": how})
        if not todo:
            raise BlkError("Say what to clean, for example clean('Customer', trim=True)")
        return self._update(self._call("clean", steps=todo))

    def dedupe(self, columns: Optional[Sequence[str]] = None) -> "Sheet":
        """Removes repeated rows (in these columns, or the ones Blake suggests) and keeps the first."""
        return self._update(self._call("clean", steps=[{"op": "removeDuplicates", "columns": list(columns or [])}]))

    def drop_empty_rows(self) -> "Sheet":
        return self._update(self._call("clean", steps=[{"op": "removeEmptyRows"}]))

    def drop_columns(self, *columns: str) -> "Sheet":
        return self._update(self._call("clean", steps=[{"op": "removeColumns", "columns": list(columns)}]))

    def set_type(self, column: str, kind: str) -> "Sheet":
        """Reads a column as text, number, money, date_dmy (31/12/2026) or date_mdy (12/31/2026)."""
        kinds = {"text": "text", "number": "number", "money": "money", "date_dmy": "dateDmy", "date_mdy": "dateMdy"}
        if kind not in kinds:
            raise BlkError(f"kind must be one of: {', '.join(kinds)}")
        return self._update(self._call("clean", steps=[{"op": "setKind", "column": column, "kind": kinds[kind]}]))

    # Calculating (SQL expressions; column names with spaces go in double quotes)

    def where(self, expr: str) -> "Sheet":
        """Keeps the rows where `expr` is true, for example "Amount > 1000"."""
        return self._update(self._call("where", expr=expr, in_place=True))

    def add_column(self, name: str, expr: str) -> "Sheet":
        """Adds a column calculated for every row, for example add_column("Tax", "Amount * 0.18")."""
        return self._update(self._call("add_column", name=name, expr=expr, in_place=True))

    def sort(self, by: Union[str, Sequence[str]], descending: bool = False) -> "Sheet":
        return self._update(self._call("sort", by=by if isinstance(by, str) else list(by), descending=descending, in_place=True))

    def pivot(self, rows: Union[str, Sequence[str]], values: str, measure: str = "sum") -> "Sheet":
        """A new sheet with `values` summed (or avg, count, min, max) for each group of `rows`."""
        return Sheet(self._call("pivot", rows=rows if isinstance(rows, str) else list(rows), values=values, measure=measure))

    def copy(self) -> "Sheet":
        return Sheet(self._call("where", expr="true"))

    # Reading

    def rows(self, offset: int = 0, limit: Optional[int] = None) -> list[dict[str, Optional[str]]]:
        """The rows as dictionaries, with values written the standard way (1234.50, 2026-10-01)."""
        page = self._call("rows", offset=offset, limit=limit)
        names = [c["name"] for c in page["columns"]]
        return [dict(zip(names, r)) for r in page["rows"]]

    def __iter__(self) -> Iterator[dict[str, Optional[str]]]:
        return iter(self.rows())

    def head(self, n: int = 5) -> list[dict[str, Optional[str]]]:
        return self.rows(limit=n)

    def to_pandas(self):
        """A pandas DataFrame, with each column typed as Blake read it."""
        folder = tempfile.mkdtemp(prefix="blk-")
        path = os.path.join(folder, "sheet.blkc")
        try:
            self._call("to_columns", path=path)
            with builtins.open(path, "rb") as file:
                return _frame(file.read())
        finally:
            try:
                os.remove(path)
                os.rmdir(folder)
            except OSError:
                pass

    # Calculating (new columns, saved as steps in the .blk)

    def running_total(self, column: str, order_by: Optional[str] = None, descending: bool = False) -> "Sheet":
        """A new column with the running total of `column`, in file order or by `order_by`."""
        step: dict = {"op": "runningTotal", "column": column}
        if order_by:
            step["order"] = {"column": order_by, "descending": descending}
        return self.clean(steps=[step])

    def percent_of_total(self, column: str) -> "Sheet":
        """A new column with what each row weighs in the total of `column`, from 0 to 100."""
        return self.clean(steps=[{"op": "percentOfTotal", "column": column}])

    def formula(self, name: str, formula: str) -> "Sheet":
        """A column calculated with a Blake formula, written like in Excel: formula("Tax", "=Amount * 0.18")."""
        return self.clean(steps=[{"op": "formula", "name": name, "formula": formula}])

    # Crossing

    def bring(
        self,
        source: Union["Sheet", PathLike],
        columns: Sequence[str],
        on: str,
        key: Optional[str] = None,
        exact: bool = False,
    ) -> Report:
        """Brings `columns` from another sheet or file, finding each row's `on` value in its `key`.

        Like Blake's "Bring columns": text keys ignore accents, dots, case and company endings
        (S.A., SAC…) unless `exact`. Left out, `key` is the same name as `on`. The report says
        how many rows found their value and which values are missing or repeated there.
        """
        target: Any = source._id if isinstance(source, Sheet) else os.fspath(source)
        answer = self._call("bring", source=target, columns=list(columns), column=on, key=key or on, exact=exact)
        summary = answer.pop("summary")
        self._update(answer)
        return report({"result": summary, "decimal": ".", "group": ","}, self._columns)

    # Reviewing (like Blake's Review menu)

    def _report(self, op: str, **fields: Any) -> Report:
        answer = self._call(op, **fields)
        self._refresh()
        return report(answer, self._columns)

    def describe(self, column: str) -> Report:
        """Count, empty cells, sum, mean, min, max and distinct values of a column."""
        return self._report("stats", column=column)

    def benford(self, column: str, test: str = "first") -> Report:
        """Benford's law on an amount column. test: "first", "first_two" or "last_two" digits."""
        tests = {"first": "first", "first_two": "firstTwo", "last_two": "lastTwo"}
        if test not in tests:
            raise BlkError(f"test must be one of: {', '.join(tests)}")
        return self._report("benford", column=column, test=tests[test])

    def repeated_amounts(self, column: str) -> Report:
        """The same exact amount many times."""
        return self._report("repeated_amounts", column=column)

    def outliers(self, column: str, by: Optional[str] = "auto", factor: float = 3) -> Report:
        """Values far from what is typical: `factor` times the typical value of their group.

        by: the column that says who each row is with (customer, supplier); "auto" lets Blake
        choose it, None compares with the whole file.
        """
        fields: dict = {"column": column, "factor": factor}
        if by != "auto":
            fields["by"] = by
        return self._report("outliers", **fields)

    def top(self, column: str, n: int = 10, lowest: bool = False, by: Optional[str] = None) -> Report:
        """The `n` rows with the highest (or lowest) values, overall or within each group of `by`."""
        return self._report("top", column=column, n=n, lowest=lowest, by=by)

    def variation(self, date: str, value: Optional[str] = None, period: Optional[str] = None) -> Report:
        """The total of `value` (or the row count) per period and how much it changes.

        period: "day", "week", "month", "quarter" or "year"; left out, Blake picks one.
        """
        return self._report("variation", date=date, value=value, period=_period(period))

    def group(self, by: str, value: Optional[str] = None, period: Optional[str] = None) -> Report:
        """Count, total, mean, min, max and share of `value` for each value of `by` (or period)."""
        return self._report("group", by=by, value=value, period=_period(period))

    def find_sum(self, column: str, target: float, margin: float = 0) -> Report:
        """Which rows add up to `target`, within `margin`; the shortest combinations first."""
        return self._report("find_sum", column=column, target=target, margin=margin)

    def check_balance(self) -> Report:
        """Rows whose balance isn't the previous balance plus their amount."""
        return self._report("check_balance")

    def problems(self) -> Report:
        """Cells that don't read as their column's type, with a safe fix when there is one."""
        return self._report("problems")

    def duplicates(self, keys: Optional[Sequence[str]] = None, limit: int = 1000) -> Report:
        """Rows repeated in `keys` (Blake suggests them if left out); `rows` lists the first `limit`.

        Each row says whether it is kept (the first of its group) or would be removed by dedupe().
        """
        answer = self._call("duplicates", keys=list(keys) if keys else None, limit=limit)
        found = answer["result"]
        page = found.pop("page")
        found["repeatedRows"] = found.pop("rows")
        marks = page.get("marks") or [[] for _ in page["cells"]]
        found["rows"] = [
            {"line": line, "keep": not marked, "cells": cells[1:]}
            for line, marked, cells in zip(page["rowNumbers"], marks, page["cells"])
        ]
        self._refresh()
        return report(answer, self._columns)

    # Charts

    def chart(
        self,
        path: PathLike,
        x: str,
        y: Optional[str] = None,
        kind: str = "bars",
        measure: Optional[str] = None,
        title: Optional[str] = None,
        limit: Optional[int] = 12,
    ) -> str:
        """Saves an Excel file with the chart's table and an editable Excel chart, like Blake.

        kind: "bars", "columns", "line", "area", "donut" or "scatter". Each value of `x` gets
        `measure` ("sum", "avg", "count", "min" or "max") of `y`, or the row count without `y`.
        Bars and donuts keep the `limit` largest and add the rest up as "Other".
        For a picture instead, use to_pandas() with your plotting library.
        """
        if kind not in CHARTS:
            raise BlkError(f"kind must be one of: {', '.join(CHARTS)}")
        return self._call(
            "chart", path=os.fspath(path), x=x, y=y, kind=kind, measure=measure, title=title, limit=limit
        )["path"]

    # Saving

    def save(self, path: PathLike, sheets: Optional[Sequence["Sheet"]] = None, names: Optional[Sequence[str]] = None) -> str:
        """Saves as .xlsx, .csv, .txt or .blk (opens in Blake). With `sheets`, all of them in one file."""
        target = os.fspath(path)
        if sheets:
            return engine().call("save_many", sheets=[s._id for s in sheets], names=list(names) if names else None, path=target)["path"]
        return self._call("save", path=target)["path"]

    def close(self) -> None:
        """Frees the engine's memory for this sheet."""
        self._call("close")


def _frame(data: bytes):
    """Reads what `to_columns` writes: blocks of bytes, each with its length and aligned to 8."""
    import numpy as np
    import pandas as pd

    try:
        import pyarrow as pa
    except ImportError:
        pa = None
    view = memoryview(data)
    at = 0

    def block() -> memoryview:
        nonlocal at
        size = int.from_bytes(view[at : at + 8], "little")
        start = at + 8
        at = start + size + (-size % 8)
        return view[start : start + size]

    header = json.loads(bytes(block()))
    rows = header["rows"]
    columns = []
    for column in header["columns"]:
        bits = block()
        valid = np.unpackbits(np.frombuffer(bits, np.uint8), bitorder="little", count=rows).astype(bool)
        kind = column["type"]
        if kind == "number":
            columns.append(np.frombuffer(block(), "<f8"))
        elif kind in ("date", "timestamp"):
            raw = np.where(valid, np.frombuffer(block(), "<i4" if kind == "date" else "<i8"), 0)
            values = raw.astype("datetime64[D]" if kind == "date" else "datetime64[us]").astype("datetime64[ns]")
            values[~valid] = np.datetime64("NaT", "ns")
            columns.append(values)
        else:
            offsets, letters = block(), block()
            if pa is not None:
                array = pa.Array.from_buffers(pa.large_string(), rows, [pa.py_buffer(bits), pa.py_buffer(offsets), pa.py_buffer(letters)])
                columns.append(pd.arrays.ArrowStringArray(array))
            else:
                ends = np.frombuffer(offsets, "<i8").tolist()
                raw = bytes(letters)
                texts = [raw[a:b].decode() if ok else None for a, b, ok in zip(ends, ends[1:], valid.tolist())]
                columns.append(pd.array(texts, dtype="string"))
    frame = pd.DataFrame(dict(enumerate(columns)), index=pd.RangeIndex(rows))
    frame.columns = [column["name"] for column in header["columns"]]
    return frame


PERIODS = ("day", "week", "month", "quarter", "year")
CHARTS = ("bars", "columns", "line", "area", "donut", "scatter")


def _period(period: Optional[str]) -> Optional[str]:
    if period is not None and period not in PERIODS:
        raise BlkError(f"period must be one of: {', '.join(PERIODS)}")
    return period


class Comparison(Sheet):
    """Two sources compared. `summary` has the counts; save it to .xlsx for every group."""

    def __init__(self, info: dict) -> None:
        super().__init__(info)
        self.summary = Summary(info.get("summary") or {})

    def __str__(self) -> str:
        return str(self.summary)

    def __repr__(self) -> str:
        return f"<blk.Comparison: {self.summary}>"


class Repeated(Sheet):
    """A sheet made by repeating the steps of a .blk with new files."""

    def __init__(self, info: dict) -> None:
        super().__init__(info)
        self.steps: int = info.get("steps", 0)
        self.skipped: list[str] = info.get("skipped", [])
        self.summary: Optional[Summary] = Summary(info["summary"]) if info.get("summary") else None
