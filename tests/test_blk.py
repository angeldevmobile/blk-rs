"""Runs against the real engine: set BLK_PATH if blk isn't installed with Blake."""

import os
import tempfile

import pytest

import blk

try:
    blk.find_blk()
except blk.BlkNotFound:
    pytest.skip("blk is not installed", allow_module_level=True)


@pytest.fixture()
def folder():
    with tempfile.TemporaryDirectory() as path:
        yield path


def make_sales():
    sales = blk.new(["Date", "Seller", "Customer", "Order no.", "Amount"])
    for i in range(200):
        sales.append(["2026-12-19", f"Seller {i % 4}", f"  customer {i % 7}  ", f"{1000 + i}", f"{100 + i * 10}.50"])
    return sales


def test_from_scratch_and_pandas():
    sales = make_sales()
    assert len(sales) == 200
    assert sales.kinds == {"Date": "date", "Seller": "text", "Customer": "text", "Order no.": "text", "Amount": "money"}
    df = sales.to_pandas()
    assert df.shape == (200, 5)
    assert str(df["Date"].dtype).startswith("datetime64")
    assert df["Amount"].iloc[0] == 100.5


def test_clean_where_add_column():
    sales = make_sales()
    sales.clean("Customer", trim=True, case="title")
    assert sales.head(1)[0]["Customer"] == "Customer 0"
    sales.where('"Amount" > 1000')
    assert len(sales) == 110
    sales.add_column("Tax", '"Amount" * 0.18')
    assert "Tax" in sales.columns


def test_pivot_and_save_many(folder):
    sales = make_sales()
    by_seller = sales.pivot(rows="Seller", values="Amount")
    assert len(by_seller) == 4
    path = sales.save(os.path.join(folder, "report.xlsx"), sheets=[sales, by_seller], names=["Sales", "By seller"])
    assert os.path.isfile(path)
    assert os.path.isfile(by_seller.save(os.path.join(folder, "by_seller.blk")))


def test_compare(folder):
    sales = make_sales()
    invoices = blk.new(["Order no.", "Amount"])
    invoices.append([[f"{1000 + i}", f"{100 + i * 10}.50"] for i in range(190)])
    invoices.append(["9999", "1.00"])
    check = blk.compare(sales, invoices, keys=["Order no."])
    assert (check.summary.matches, check.summary.only_a, check.summary.only_b) == (190, 10, 1)
    assert "190 matches" in str(check)
    assert os.path.isfile(check.save(os.path.join(folder, "check.xlsx")))


def test_query_and_errors(folder):
    sales = make_sales()
    totals = blk.query('SELECT "Seller", COUNT(*) AS n FROM s GROUP BY 1 ORDER BY 1', s=sales)
    assert [float(r["n"]) for r in totals.rows()] == [50] * 4
    with pytest.raises(blk.BlkError, match="Amountt"):
        sales.where('"Amountt" > 1')
    copy = os.path.join(folder, "sales.csv")
    sales.save(copy)
    blk.open(copy)
    with pytest.raises(blk.BlkError):
        sales.save(copy)


def test_from_pandas_roundtrip():
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame({"Day": pd.to_datetime(["2026-12-01", "2026-12-02"]), "Total": [10.5, None], "Note": ["a", "b"]})
    sheet = blk.from_pandas(frame)
    back = sheet.to_pandas()
    assert back["Total"].isna().tolist() == [False, True]
    assert back["Note"].tolist() == ["a", "b"]


def test_to_pandas_types_and_empty_cells():
    pd = pytest.importorskip("pandas")
    sheet = blk.new(["When", "Total", "Note", "Count"], name="Mixed")
    sheet.append([("2026-12-01", "10.5", "año ñandú", "3"), (None, None, None, None), ("2026-12-03", "7", "", "4")])
    df = sheet.to_pandas()
    assert df.shape == (3, 4)
    assert list(df.columns) == ["When", "Total", "Note", "Count"]
    assert str(df["When"].dtype).startswith("datetime64")
    assert df["When"].isna().tolist() == [False, True, False]
    assert df["When"].iloc[2] == pd.Timestamp("2026-12-03")
    assert df["Total"].tolist()[0] == 10.5 and pd.isna(df["Total"].iloc[1])
    assert df["Note"].iloc[0] == "año ñandú" and pd.isna(df["Note"].iloc[1])
    assert df["Count"].sum() == 7


def test_to_pandas_after_plan():
    pytest.importorskip("pandas")
    sales = make_sales()
    sales.where('"Amount" > 1000').add_column("Tax", '"Amount" * 0.18')
    df = sales.to_pandas()
    assert len(df) == len(sales) == 110
    assert "Tax" in df.columns
    assert abs(df["Tax"].iloc[0] - df["Amount"].iloc[0] * 0.18) < 1e-9


def test_from_pandas_keeps_name_and_dates():
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame({"Day": pd.to_datetime(["2026-12-01", "2026-12-02"]), "Code": ["007", "010"]})
    sheet = blk.from_pandas(frame, name="Codes")
    assert sheet.name == "Codes"
    assert sheet.kinds["Day"] == "date"
    assert sheet.to_pandas()["Code"].tolist() == ["007", "010"]


def test_read_csv_fast_path(folder):
    path = os.path.join(folder, "orders.csv")
    with open(path, "w", encoding="utf-8") as file:
        file.write("Day;Seller;Total\n01/12/2026;Ana;10,5\n02/12/2026;Luis;20\n03/12/2026;Ana;\n")
    orders = blk.read_csv(path, sep=";", decimal=",", date_format="%d/%m/%Y")
    assert orders.name == "orders"
    assert orders.kinds == {"Day": "date", "Seller": "text", "Total": "number"}
    assert len(orders) == 3
    orders.where('"Seller" = \'Ana\'')
    assert [row["Total"] for row in orders.rows()] == ["10.5", None]
    orders.clean("Seller", case="upper")
    assert orders.head(1)[0]["Seller"] == "ANA"
    orders.append([("2026-12-04", "PEDRO", "5")])
    assert len(orders) == 3


def test_to_pandas_keeps_row_order():
    pytest.importorskip("pandas")
    sales = make_sales()
    sales.sort("Amount", descending=True)
    df = sales.to_pandas()
    assert df["Amount"].is_monotonic_decreasing
    assert df["Order no."].tolist() == [row["Order no."] for row in sales.rows()]
