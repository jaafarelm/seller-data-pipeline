"""Step 4: estimated profit per product, and a decision for each one.

What is real and what is assumed is kept separate:
- Real, from the data: sales, returns, trend, and the business's own Amazon fees,
  bank charges and commission.
- Assumed, because the data has no costs: the cost of goods and the handling costs
  in Assumptions below. With a seller's real cost prices these become exact.
"""
from dataclasses import asdict, dataclass

import duckdb
import pandas as pd

FEE_TYPES = ("amazon_fee", "bank_charges", "commission")
DECISIONS = ("Fix first", "Reorder", "Watch", "Review", "Keep")


@dataclass(frozen=True)
class Assumptions:
    cost_of_goods_share: float = 0.50   # product cost as a share of net sales
    cost_per_sales_line: float = 0.40   # picking and packing, £ per order line
    cost_per_return_line: float = 1.00  # handling, £ per returned line
    top_share: float = 0.20             # "top earners" = top 20% of products by profit
    min_prior_sales: float = 200.0      # below this, a trend is too small to read
    high_return_rate: float = 0.10      # at least 10% of sales returned...
    high_return_multiple: float = 2.0   # ...and at least twice the business average
    growth_to_reorder: float = 0.10     # top earner growing at least 10%
    fall_to_watch: float = -0.25        # top earner falling at least 25%
    seasonal_share: float = 0.60        # 60%+ of sales in September to December


def load_inputs(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, dict]:
    """Product table and the business's fees for the analysis window."""
    products = con.execute("SELECT * FROM mart_product ORDER BY stock_code").df()
    rows = con.execute(
        "SELECT non_product_type, -SUM(value) FROM mart_window_non_product "
        "GROUP BY non_product_type").fetchall()
    fees = {fee: 0.0 for fee in FEE_TYPES}
    fees.update({name: float(value) for name, value in rows if name in FEE_TYPES})
    return products, fees


def estimate(products: pd.DataFrame, fees: dict,
             a: Assumptions = Assumptions()) -> pd.DataFrame:
    """Add estimated costs, profit, trend and a decision to each product."""
    df = products.copy()
    money = ["gross_sales", "returns_value", "sales_recent_6m", "sales_prior_6m", "sales_sep_to_dec"]
    df[money] = df[money].astype(float)
    df = df[(df["gross_sales"] > 0) | (df["returns_value"] > 0)].copy()

    df["net_sales"] = df["gross_sales"] - df["returns_value"]
    df["return_rate"] = (df["returns_value"] / df["gross_sales"]).where(df["gross_sales"] > 0)
    positive_sales = df["net_sales"].clip(lower=0)
    df["cost_of_goods"] = a.cost_of_goods_share * positive_sales
    df["fees_allocated"] = sum(fees.values()) * positive_sales / positive_sales.sum()
    df["handling"] = (a.cost_per_sales_line * df["sale_lines"]
                      + a.cost_per_return_line * df["return_lines"])
    df["est_profit"] = df["net_sales"] - df["cost_of_goods"] - df["fees_allocated"] - df["handling"]
    df["growth"] = ((df["sales_recent_6m"] - df["sales_prior_6m"]) / df["sales_prior_6m"]).where(
        df["sales_prior_6m"] >= a.min_prior_sales)
    df["seasonal"] = df["sales_sep_to_dec"] >= a.seasonal_share * df["gross_sales"]

    business_return_rate = df["returns_value"].sum() / df["gross_sales"].sum()
    return_threshold = max(a.high_return_rate, a.high_return_multiple * business_return_rate)
    top_cut = df["est_profit"].quantile(1 - a.top_share)
    half_cut = df["est_profit"].median()
    median_sales = df["gross_sales"].median()

    def decide(row) -> tuple[str, str]:
        growth = row["growth"]
        if row["est_profit"] <= 0:
            return "Review", "Costs more to sell and handle than it brings in"
        if row["return_rate"] >= return_threshold and row["gross_sales"] >= median_sales:
            return "Fix first", f"{row['return_rate']:.0%} of sales come back"
        if row["est_profit"] >= top_cut and pd.notna(growth) and growth >= a.growth_to_reorder:
            note = "; Christmas line, order for next season" if row["seasonal"] else ""
            return "Reorder", f"Top earner, up {growth:.0%} on last year{note}"
        if row["est_profit"] >= top_cut and pd.notna(growth) and growth <= a.fall_to_watch:
            return "Watch", f"Top earner, down {abs(growth):.0%} on last year"
        if row["est_profit"] < half_cut:
            return "Review", "In the half of the range that earns least"
        return "Keep", ""

    decisions = df.apply(decide, axis=1, result_type="expand")
    df["decision"], df["reason"] = decisions[0], decisions[1]
    df.attrs.update(assumptions=asdict(a), fees=fees,
                    business_return_rate=float(business_return_rate),
                    return_threshold=float(return_threshold),
                    top_cut=float(top_cut), half_cut=float(half_cut))
    # stock_code breaks ties, so the order is the same on every run
    return df.sort_values(["est_profit", "stock_code"], ascending=[False, True]).reset_index(drop=True)


def decisions_changed(products: pd.DataFrame, fees: dict, share: float) -> int:
    """How many decisions change if the cost-of-goods assumption is `share` instead of 50%."""
    base = estimate(products, fees)[["stock_code", "decision"]]
    alt = estimate(products, fees, Assumptions(cost_of_goods_share=share))[["stock_code", "decision"]]
    merged = base.merge(alt, on="stock_code", suffixes=("", "_alt"))
    return int((merged["decision"] != merged["decision_alt"]).sum())
