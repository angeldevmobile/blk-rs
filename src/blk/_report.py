from __future__ import annotations

import re
from typing import Any, Optional

# Fields Blake writes as amounts on screen ("1.234,50", "−84,00"): they come back as numbers.
AMOUNTS = {
    "sum", "mean", "min", "max", "total", "change", "typical", "extra_amount", "target", "difference",
    "previous", "amount", "expected", "actual", "drift", "shown",
}
SHOWN_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
CAMEL = re.compile(r"(?<!^)(?=[A-Z])")


def _snake(name: str) -> str:
    return CAMEL.sub("_", name).lower()


class _Reader:
    """Turns what Blake shows ("1.234,50", "01/12/2026") into values (1234.5, "2026-12-01")."""

    def __init__(self, decimal: str, group: str, kinds: list[str]) -> None:
        self.decimal, self.group, self.kinds = decimal, group, kinds

    def date(self, text: str) -> str:
        found = SHOWN_DATE.match(text)
        return f"{found[3]}-{found[2]}-{found[1]}" if found else text

    def number(self, text: str) -> Any:
        plain = text.strip().replace(self.group, "").replace(self.decimal, ".").replace("−", "-").lstrip("+")
        try:
            return float(plain)
        except ValueError:
            return self.date(text)

    def cell(self, text: Optional[str], kind: str) -> Any:
        if text is None or text == "":
            return None
        if kind in ("number", "money"):
            return self.number(text)
        if kind == "date":
            return self.date(text)
        return text

    def cells(self, cells: list, names: list[str]) -> dict[str, Any]:
        return {name: self.cell(text, kind) for name, kind, text in zip(names, self.kinds, cells)}

    def value(self, key: str, value: Any, names: list[str]) -> Any:
        if isinstance(value, dict):
            return {_snake(k): self.value(_snake(k), v, names) for k, v in value.items()}
        if isinstance(value, list):
            if key == "cells" and not any(isinstance(v, dict) for v in value):
                return self.cells(value, names)
            return [self.value(key, v, names) for v in value]
        if isinstance(value, str):
            return self.number(value) if key in AMOUNTS else self.date(value)
        return value


class Report:
    """A calculation or review from Blake. Fields are attributes; `rows` are dictionaries.

    Amounts come back as numbers and dates as "YYYY-MM-DD". `to_pandas()` gives the rows as a
    DataFrame, with each row's cells as columns.
    """

    def __init__(self, data: dict) -> None:
        self._data = data

    def __getattr__(self, name: str) -> Any:
        try:
            return self._data[name]
        except KeyError:
            raise AttributeError(name) from None

    def __getitem__(self, name: str) -> Any:
        return self._data[name]

    def __dir__(self) -> list[str]:
        return sorted(self._data)

    def to_dict(self) -> dict:
        return dict(self._data)

    def to_pandas(self, field: str = "rows"):
        """The rows (or another list, like "digits") as a pandas DataFrame."""
        import pandas as pd

        flat = []
        for row in self._data.get(field) or []:
            row = dict(row)
            cells = row.pop("cells", None)
            flat.append({**row, **(cells or {})})
        return pd.DataFrame(flat)

    def __repr__(self) -> str:
        shown = {k: (f"[{len(v)} items]" if isinstance(v, list) else v) for k, v in self._data.items()}
        return f"<blk.Report {shown}>"


def report(answer: dict, columns: list[dict]) -> Report:
    names = [c["name"] for c in columns]
    reader = _Reader(answer["decimal"], answer["group"], [c["kind"] for c in columns])
    return Report(reader.value("", answer["result"], names))
