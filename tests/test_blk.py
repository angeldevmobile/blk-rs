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


def test_show_needs_a_blk(folder):
    with pytest.raises(blk.BlkError, match=".blk"):
        make_sales().show(os.path.join(folder, "sales.xlsx"))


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


def make_orders():
    orders = blk.new(["Date", "Customer", "Order no.", "Amount", "Balance"], name="Orders")
    rows, balance = [], 0.0
    for i in range(120):
        amount = 9000.0 if i == 50 else 100.0 + (i % 10) * 10
        balance += amount
        if i == 80:
            balance += 5
        rows.append((f"2026-{1 + i // 10:02d}-{1 + i % 10:02d}", f"Customer {i % 3}", f"P-{i}", f"{amount:.2f}", f"{balance:.2f}"))
    orders.append(rows)
    return orders


def test_calculations():
    sales = make_sales()
    sales.running_total("Amount").percent_of_total("Amount").formula("Tax", "=Amount * 0.18")
    assert {"Amount running total", "% of total of Amount", "Tax"} <= set(sales.columns)
    first = sales.head(1)[0]
    assert float(first["Tax"]) == pytest.approx(100.5 * 0.18)


def test_describe_top_and_group():
    sales = make_sales()
    stats = sales.describe("Amount")
    assert stats.count == 200
    assert stats.sum == pytest.approx(sum(100.5 + i * 10 for i in range(200)))
    top = sales.top("Amount", n=3)
    assert [row["cells"]["Amount"] for row in top.rows] == [2090.5, 2080.5, 2070.5]
    assert top.rows[0]["rank"] == 1
    groups = sales.group("Seller", value="Amount")
    assert sum(row["count"] for row in groups.rows) == 200
    assert len(groups.to_pandas()) == 4


def test_outliers_variation_and_balance():
    orders = make_orders()
    found = orders.outliers("Amount", by=None)
    assert found.count >= 1
    assert found.rows[0]["cells"]["Amount"] == 9000.0
    assert found.rows[0]["cells"]["Date"] == "2026-06-01"
    months = orders.variation("Date", value="Amount", period="month")
    assert len(months.rows) == 12
    assert months.rows[0]["total"] == pytest.approx(sum(100.0 + i * 10 for i in range(10)))
    balance = orders.check_balance()
    assert balance.breaks == 1
    with pytest.raises(blk.BlkError):
        orders.variation("Date", period="decade")


def test_benford_find_sum_duplicates_and_problems(folder):
    orders = make_orders()
    benford = orders.benford("Amount")
    assert benford.analyzed == 120 and len(benford.digits) == 9
    assert len(benford.to_pandas("digits")) == 9
    small = blk.new(["Item", "Amount"])
    small.append([("a", "10"), ("b", "20"), ("c", "35"), ("d", "15"), ("a", "10")])
    combos = small.find_sum("Amount", 50)
    assert combos.combos[0]["sum"] == 50.0
    repeated = small.duplicates(["Item", "Amount"])
    assert repeated.groups == 1 and repeated.surplus == 1
    assert [row["keep"] for row in repeated.rows] == [True, False]
    path = os.path.join(folder, "messy.csv")
    with open(path, "w", encoding="utf-8") as file:
        file.write("Amount\n" + "".join(f"{10 + i}\n" for i in range(60)) + "pending\n")
    problems = blk.open(path).problems()
    assert problems.total == 1
    assert problems.cells[0]["content"] == "pending" and problems.cells[0]["line"] == 61


def test_bring_from_sheet_and_file(folder):
    orders = blk.new(["Order no.", "Customer", "Amount"])
    orders.append([("1", "Textiles Andes", "10"), ("2", "Logística del Sur", "20"), ("3", "Nobody", "5")])
    customers = blk.new(["Company", "City"])
    customers.append([("TEXTILES ANDES S.A.C.", "Lima"), ("Logistica del Sur", "Arequipa")])
    found = orders.bring(customers, ["City"], on="Customer", key="Company")
    assert found.found == 2 and found.missing == 1 and found.missing_values == ["Nobody"]
    assert [row["City"] for row in orders.rows()] == ["Lima", "Arequipa", None]
    path = os.path.join(folder, "sellers.csv")
    with open(path, "w", encoding="utf-8") as file:
        file.write("Order no.;Seller\n1;Ana\n2;Luis\n3;Ana\n")
    orders.bring(path, ["Seller"], on="Order no.")
    assert [row["Seller"] for row in orders.rows()] == ["Ana", "Luis", "Ana"]


def test_chart_to_excel(folder):
    import zipfile

    sales = make_sales()
    path = sales.chart(os.path.join(folder, "by_seller.xlsx"), x="Seller", y="Amount")
    with zipfile.ZipFile(path) as book:
        assert any(name.startswith("xl/charts/chart") for name in book.namelist())
    table = blk.open(path)
    assert table.columns[:2] == ["Seller", "Amount"]
    assert len(table) == 5
    few = blk.open(sales.chart(os.path.join(folder, "few.xlsx"), x="Customer", limit=3))
    rows = few.rows()
    assert len(rows) == 4 and rows[2]["Customer"] == "Other" and rows[3]["Customer"] == "Total"
    with pytest.raises(blk.BlkError):
        sales.chart(os.path.join(folder, "bad.csv"), x="Seller")
