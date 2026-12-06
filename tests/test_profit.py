"""Tests for the profit estimate and the decision rules."""
import pandas as pd
import pytest

from seller_pipeline.profit import Assumptions, estimate, load_inputs


def test_fees_come_from_the_window_only(warehouse):
    con, _ = warehouse
    _, fees = load_inputs(con)
    assert fees["amazon_fee"] == pytest.approx(500.0)


def test_profit_arithmetic(warehouse):
    con, _ = warehouse
    products, fees = load_inputs(con)
    a = Assumptions()
    df = estimate(products, fees, a).set_index("stock_code")
    lamp = df.loc["10002"]
    assert lamp["gross_sales"] == pytest.approx(90.0)        # 3 x £30, in the window
    assert lamp["returns_value"] == pytest.approx(30.0)      # one returned
    assert lamp["net_sales"] == pytest.approx(60.0)
    assert lamp["cost_of_goods"] == pytest.approx(60.0 * a.cost_of_goods_share)
    assert lamp["handling"] == pytest.approx(a.cost_per_sales_line + a.cost_per_return_line)
    assert df["fees_allocated"].sum() == pytest.approx(sum(fees.values()))


def test_write_off_notes_never_become_product_names(warehouse):
    con, _ = warehouse
    products, _ = load_inputs(con)
    names = products.set_index("stock_code")["description"]
    assert names["10005"] == "CANDLE"   # its write-off line only says "damaged"


def test_reversed_orders_do_not_inflate_sales(warehouse):
    con, _ = warehouse
    products, fees = load_inputs(con)
    df = estimate(products, fees)
    assert "10003" not in set(df["stock_code"])   # the cancelled vase order never became a sale
    assert "10004" not in set(df["stock_code"])   # nor did the reversed basket line


def make_products(rows):
    columns = ["stock_code", "description", "gross_sales", "units_sold", "sale_lines",
               "returns_value", "return_lines", "units_written_off", "sales_recent_6m",
               "sales_prior_6m", "sales_sep_to_dec", "last_sale_ts"]
    return pd.DataFrame(rows, columns=columns)


def test_decision_rules():
    ts = pd.Timestamp("2011-12-01")
    products = make_products([
        # code, name, gross, units, lines, returns, return lines, write-offs, recent, prior, sep-dec, last
        ("A", "GROWING STAR", 10000, 1000, 50, 100, 2, 0, 6000, 4000, 3000, ts),
        ("B", "FALLING STAR", 9000, 900, 50, 90, 2, 0, 3000, 6000, 3000, ts),
        ("C", "RETURNS PROBLEM", 5000, 500, 40, 1500, 30, 0, 2500, 2500, 1000, ts),
        ("D", "TINY ITEM", 2, 2, 20, 0, 0, 0, 1, 1, 1, ts),
        ("E", "STEADY", 4000, 400, 30, 40, 1, 0, 2000, 2000, 1000, ts),
        ("F", "SMALL STEADY", 300, 30, 10, 0, 0, 0, 150, 150, 100, ts),
    ])
    df = estimate(products, {"amazon_fee": 0.0}, Assumptions(top_share=0.4)).set_index("stock_code")
    assert df.loc["A", "decision"] == "Reorder"
    assert df.loc["B", "decision"] == "Watch"
    assert df.loc["C", "decision"] == "Fix first"
    assert df.loc["D", "decision"] == "Review"
