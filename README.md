# blk

Blake's engine from Python: open, clean, compare, query and save Excel and CSV files.
The engine is written in Rust and runs on your computer; your data never leaves it.

blk needs [Blake](https://blake.fluxtechsoft.com) 0.6.1 or later installed, with a Pro or Business plan.
From Blake 0.6.2, `show()` opens the sheet unsaved, so Save asks where to keep it.

```
pip install blk
pip install "blk[pandas]"   # to move data to and from pandas
```

## Example

```python
import blk

orders = blk.open("orders.xlsx")              # dates, amounts and separators read like in Blake
orders.clean("Customer", trim=True, case="title")
orders.where('"Amount" > 1000')
orders.add_column("Tax", '"Amount" * 0.18')

by_seller = orders.pivot(rows="Seller", values="Amount")
print(by_seller.head())

result = blk.compare(orders, "invoices.csv", keys=["Order no."])
print(result.summary)                          # 35 matches · 2 differences · 1 only in A · 1 only in B
result.save("comparison.xlsx")
```

## Calculate and review

The same checks as Blake's Review menu. Amounts come back as numbers, and `to_pandas()` gives
the rows as a DataFrame.

```python
orders.running_total("Amount")
orders.formula("Tax", "=Amount * 0.18")

orders.top("Amount", n=10).to_pandas()
orders.variation("Date", value="Amount", period="month").to_pandas()
orders.outliers("Amount")             # far from what is typical for each customer
orders.benford("Amount").fit
orders.duplicates(["Order no."]).surplus
orders.find_sum("Amount", 1250.00)     # which rows add up to this amount
orders.check_balance().breaks
```

## Bring columns and charts

```python
orders.bring(customers, ["City"], on="Customer", key="Company")   # "Textiles Andes" finds "TEXTILES ANDES S.A.C."
orders.bring("sellers.csv", ["Seller"], on="Order no.")

orders.chart("sales-by-seller.xlsx", x="Seller", y="Amount")      # an editable Excel chart
orders.chart("customers.xlsx", x="Customer", kind="donut", limit=6)
```

## Reading files

- `blk.open(path)` reads files from other systems: mixed date formats, amounts with
  commas or dots, titles above the header, Excel with several sheets.
- `blk.read_csv(path, sep=";", decimal=",", date_format="%d/%m/%Y")` reads clean CSV
  files whose format you know, in a fraction of a second for millions of rows.

## Speed and memory

Filters, new columns, sorting, grouping and SQL are chained and run once, when you need the
result. The engine keeps to a memory limit and uses the disk for what doesn't fit, so files
larger than your computer's memory still work.

## pandas

```python
df = orders.to_pandas()          # columns typed: numbers, dates and text
sheet = blk.from_pandas(df)      # and back
```

## Automations

```python
log = blk.new(["Date", "Order no.", "Amount"])
log.append([("2026-12-01", "A-1001", 250.0)])
log.save("daily.blk")            # opens in Blake
log.show()                       # opens it in Blake now, like df.plot()

blk.repeat("monthly-close.blk", a="orders-december.xlsx").save("close-december.xlsx")
```

## License

This library is licensed under either of [MIT](https://github.com/angeldevmobile/blk-rs/blob/main/LICENSE-MIT) or [Apache 2.0](https://github.com/angeldevmobile/blk-rs/blob/main/LICENSE-APACHE),
at your option. Blake and its engine are licensed separately.
