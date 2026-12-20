from __future__ import annotations

from typing import Any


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
