"""Shared fixtures: a tiny, hand-made export that contains every trap the pipeline handles."""
import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from seller_pipeline.config import Window  # noqa: E402
from seller_pipeline.warehouse import build  # noqa: E402

FIXTURE_WINDOW = Window(start="2011-01-01", end="2012-01-01", recent_start="2011-07-01",
                        prior_start="2010-07-01", prior_end="2011-01-01")

COLUMNS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price",
           "Customer ID", "Country"]

# Each row: (invoice, stock code, description, quantity, timestamp, price, customer)
SHEET_1 = [
    ("500001", "10001", "MUG RED", 10, "2010-07-05 10:00", 2.00, 1),       # sale, prior period
    ("500002", "10002", "LAMP", 2, "2010-08-01 11:00", 30.00, 2),          # sale, prior period
    ("500003", "10001", "MUG RED", 5, "2010-12-30 09:00", 2.00, 3),        # in BOTH sheets (overlap)
]
SHEET_2 = [
    ("500003", "10001", "MUG RED", 5, "2010-12-30 09:00", 2.00, 3),        # repeated across sheets
    ("500010", "10001", "MUG RED", 20, "2011-07-10 10:00", 2.00, 1),       # sale
    ("500010", "10001", "MUG RED", 20, "2011-07-10 10:00", 2.00, 1),       # exact duplicate within sheet
    ("500011", "10002", "LAMP", 3, "2011-08-01 10:00", 30.00, 2),          # sale
    ("C500012", "10002", "LAMP", -1, "2011-08-09 10:00", 30.00, 2),        # real return, a week later
    ("500013", "10003", "VASE", 1000, "2011-09-01 09:00", 1.50, 4),        # huge order...
    ("C500014", "10003", "VASE", -1000, "2011-09-01 09:12", 1.50, 4),      # ...cancelled 12 minutes later
    ("500015", "10004", "BASKET", 60, "2011-10-01 15:28", 600.00, 5),      # wrong line...
    ("C500016", "M", "Manual", -1, "2011-10-01 15:31", 36000.00, 5),       # ...reversed by a manual credit
    ("500017", "POST", "POSTAGE", 1, "2011-10-02 10:00", 15.00, 2),        # postage income
    ("C500018", "AMAZONFEE", "AMAZON FEE", -1, "2011-10-03 10:00", 500.00, None),  # a fee, not a return
    ("500019", "10005", "damaged", -12, "2011-10-04 10:00", 0.00, None),   # stock write-off, with a note
    ("500020", "10005", "CANDLE", 6, "2011-10-05 10:00", 0.00, 6),         # zero-price line
    ("500021", "10005", "CANDLE", 4, "2011-11-05 10:00", 1.25, 6),         # sale
]


def _frame(rows):
    frame = pd.DataFrame(rows, columns=["Invoice", "StockCode", "Description", "Quantity",
                                        "InvoiceDate", "Price", "Customer ID"])
    frame["InvoiceDate"] = pd.to_datetime(frame["InvoiceDate"])
    frame["Customer ID"] = frame["Customer ID"].astype("float64")
    frame["Country"] = "United Kingdom"
    return frame[COLUMNS]


def write_fixture(folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in (("Year 2009-2010", SHEET_1), ("Year 2010-2011", SHEET_2)):
        frame = _frame(rows)
        frame["source_sheet"] = name
        frame["source_row"] = range(2, len(frame) + 2)
        frame.to_parquet(folder / (name.lower().replace(" ", "_") + ".parquet"), index=False)
    return str(folder / "*.parquet")


@pytest.fixture
def warehouse(tmp_path):
    """A DuckDB warehouse built from the fixture export. Yields (connection, interim glob)."""
    interim_glob = write_fixture(tmp_path / "interim")
    con = duckdb.connect()
    build(con, interim_glob, window=FIXTURE_WINDOW)
    yield con, interim_glob
    con.close()
