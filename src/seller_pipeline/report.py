"""Step 5: the one-page profit check a shop owner can read.

Every number on the page is computed from the warehouse here. Nothing is typed in by hand.

Outputs, in reports/:
- profit_check_sample.html   the page itself
- profit_check_sample.png    for pasting into an email (needs Playwright, optional)
- profit_check_sample.pdf    for printing or the website (needs Playwright, optional)
- product_decisions.csv      every product, its estimated profit and its decision
"""
from html import escape

import duckdb
import pandas as pd

from .config import REPORTS_DIR, WINDOW
from .profit import Assumptions, decisions_changed, estimate, load_inputs
from .warehouse import connect

AUTHOR = "Jaafar Elmasbahy"
WEBSITE = "jaafarelm.github.io"
CREDIT = ("Data: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository. "
          "https://doi.org/10.24432/C5CG6D. Licensed CC BY 4.0; cleaned, reclassified and aggregated.")


# ---------------------------------------------------------------- numbers

def gather(con: duckdb.DuckDBPyConnection, df: pd.DataFrame, products: pd.DataFrame,
           fees: dict) -> dict:
    """Collect every figure the page shows."""
    w = WINDOW
    one = lambda sql: con.execute(sql).fetchone()  # noqa: E731
    in_window = (f"invoice_ts >= TIMESTAMP '{w.start}' AND invoice_ts < TIMESTAMP '{w.end}'")

    rows_total = one("SELECT COUNT(*) FROM staging_lines")[0]
    overlap_rows, overlap_value = one(
        "SELECT SUM(row_count), SUM(value) FROM mart_reconciliation "
        "WHERE detail = 'repeated_across_sheets'")
    overlap_from, overlap_to = one(
        "SELECT MIN(invoice_ts), MAX(invoice_ts) FROM classified_lines "
        "WHERE detail = 'repeated_across_sheets'")

    credits = con.execute(f"""
        SELECT category, COALESCE(detail, '') AS detail, -SUM(line_value) AS value
        FROM classified_lines WHERE invoice LIKE 'C%' AND {in_window}
        GROUP BY ALL""").df()
    credit = lambda cat, det=None: float(credits.loc[  # noqa: E731
        (credits.category == cat) & ((credits.detail == det) if det else True), "value"].sum())

    biggest = con.execute(f"""
        WITH c AS (SELECT * FROM classified_lines
                   WHERE detail = 'cancelled_same_day' AND invoice LIKE 'C%' AND {in_window}
                   ORDER BY line_value LIMIT 1)
        SELECT c.description, -c.quantity, -c.line_value,
               DATE_DIFF('minute', s.invoice_ts, c.invoice_ts)
        FROM c JOIN classified_lines s
          ON s.detail = 'cancelled_same_day' AND s.invoice NOT LIKE 'C%'
         AND s.stock_code = c.stock_code AND s.customer_id = c.customer_id
         AND s.quantity = -c.quantity AND CAST(s.invoice_ts AS DATE) = CAST(c.invoice_ts AS DATE)
        LIMIT 1""").fetchone()

    postage = float(one(
        "SELECT COALESCE(SUM(value), 0) FROM mart_window_non_product "
        "WHERE non_product_type = 'postage_income'")[0])

    ranked = df.sort_values(["est_profit", "stock_code"], ascending=[False, True]).reset_index(drop=True)
    n = len(ranked)
    total_profit = ranked["est_profit"].sum()
    top = ranked.head(int(0.2 * n))
    bottom = ranked.iloc[int(0.5 * n):]

    def pick(frame: pd.DataFrame, by: str) -> pd.Series:
        return frame.sort_values([by, "stock_code"], ascending=[False, True]).iloc[0]

    reorder = df[df.decision == "Reorder"]
    examples = [
        pick(df[df.decision == "Watch"], "est_profit"),
        pick(reorder[~reorder.seasonal], "est_profit"),
        pick(reorder[reorder.seasonal], "est_profit"),
        pick(df[df.decision == "Fix first"], "returns_value"),
        pick(bottom[(bottom.decision == "Review") & (bottom.est_profit > 0)
                    & ~(bottom.growth > 0)], "sale_lines"),
    ]

    return {
        "rows_total": rows_total,
        "overlap_rows": int(overlap_rows), "overlap_value": float(overlap_value),
        "overlap_from": overlap_from, "overlap_to": overlap_to,
        "credits_total": float(credits["value"].sum()),
        "credits_returns": credit("cancellation"),
        "credits_same_day": credit("reversed_entry"),
        "credits_amazon": credit("non_product", "amazon_fee"),
        "credits_manual": credit("non_product", "manual_adjustment"),
        "biggest_cancel": biggest,
        "postage": postage,
        "gross": float(df["gross_sales"].sum()),
        "returns": float(df["returns_value"].sum()),
        "return_rate": df.attrs["business_return_rate"],
        "net": float(df["net_sales"].sum()),
        "fees": fees,
        "profit": float(total_profit),
        "products": n,
        "top_share": float(top["est_profit"].sum() / total_profit),
        "bottom_share": float(bottom["est_profit"].sum() / total_profit),
        "bottom_count": len(bottom),
        "bottom_lines_share": float(bottom["sale_lines"].sum() / ranked["sale_lines"].sum()),
        "middle_share": float(1 - top["est_profit"].sum() / total_profit
                              - bottom["est_profit"].sum() / total_profit),
        "counts": df["decision"].value_counts().to_dict(),
        "return_threshold": df.attrs["return_threshold"],
        # counted directly, so each sentence states exactly what it counts
        "falling_top": int(((df["est_profit"] >= df.attrs["top_cut"])
                            & (df["growth"] <= Assumptions().fall_to_watch)).sum()),
        "high_return_sellers": int(((df["return_rate"] >= df.attrs["return_threshold"])
                                    & (df["gross_sales"] >= df["gross_sales"].median())).sum()),
        "examples": examples,
        "changed_40": decisions_changed(products, fees, 0.40),
        "changed_60": decisions_changed(products, fees, 0.60),
        "assumptions": Assumptions(),
    }


# ---------------------------------------------------------------- formatting

def money(x: float, short: bool = False) -> str:
    if short and abs(x) >= 1_000_000:
        return f"£{x / 1_000_000:.2f}m"
    return f"£{x:,.0f}"


def thousands(x: float) -> str:
    return f"£{x / 1000:,.0f}k"


def pct(x: float, digits: int = 0) -> str:
    return f"{x:.{digits}%}"


def title_case(text: str) -> str:
    small = {"of", "and", "for", "with", "on", "in", "the", "a"}
    words = text.replace(" ,", ",").strip().lower().split()
    return " ".join(w if (i and w in small) else w[:1].upper() + w[1:] for i, w in enumerate(words))


CHIP = {"Reorder": "go", "Watch": "warn", "Fix first": "stop", "Review": "muted", "Keep": "muted"}


# ---------------------------------------------------------------- page

def build_html(f: dict) -> str:
    a = f["assumptions"]
    desc, qty, value, minutes = f["biggest_cancel"]
    window = (f"{pd.Timestamp(WINDOW.start):%-d %B %Y} to "
              f"{pd.Timestamp(WINDOW.end) - pd.Timedelta(days=1):%-d %B %Y}")
    share_returns = f["credits_returns"] / f["credits_total"]

    rows = []
    for p in f["examples"]:
        trend = "too new to compare" if pd.isna(p["growth"]) else (
            f"{'up' if p['growth'] >= 0 else 'down'} {abs(p['growth']):.0%}")
        reason = {
            "Watch": "Best earner, but falling. Find out why before reordering.",
            "Fix first": f"{pct(p['return_rate'])} of sales come back. Fix the cause first.",
            "Review": (f"{int(p['sale_lines']):,} order lines to pick and pack for "
                       f"{money(p['net_sales'])} of sales."),
        }.get(p["decision"], "Growing top earner." + (
            " Christmas line: order for next season." if p["seasonal"] else ""))
        rows.append(f"""
        <tr>
          <td class="prod">{escape(title_case(p['description']))}<span>{escape(reason)}</span></td>
          <td class="num">{money(p['net_sales'])}</td>
          <td class="num">{pct(p['return_rate'], 1)}</td>
          <td class="num">{trend}</td>
          <td class="num">{money(p['est_profit'])}</td>
          <td><b class="chip {CHIP[p['decision']]}">{p['decision']}</b></td>
        </tr>""")

    watch = f["examples"][0]
    fix = f["examples"][3]
    fees = f["fees"]

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Sample profit check, {AUTHOR}</title>
<style>
  @page {{ size: A4; margin: 0; }}
  :root {{ --ink:#13233f; --muted:#5b6473; --rule:#e3e6eb; --accent:#0f766e; --paper:#ffffff;
           --soft:#f5f7f9; --go:#1e7b3a; --go-bg:#e6f4ea; --warn:#8a5300; --warn-bg:#fff1d6;
           --stop:#b42318; --stop-bg:#fdecea; --grey:#475467; --grey-bg:#eef0f3; }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; background: var(--paper); }}
  body {{ font-family: Inter, "Segoe UI", Helvetica, Arial, sans-serif; color: var(--ink);
          font-size: 8.1pt; line-height: 1.34; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .page {{ width: 210mm; height: 297mm; padding: 10mm 12.5mm 8mm; display: flex; flex-direction: column;
           gap: 3.4mm; overflow: hidden; }}
  header {{ border-bottom: 2px solid var(--ink); padding-bottom: 3mm; }}
  .eyebrow {{ font-size: 7.2pt; letter-spacing: .12em; text-transform: uppercase; color: var(--accent);
              font-weight: 700; margin: 0 0 1.5mm; }}
  h1 {{ font-size: 18pt; line-height: 1.12; margin: 0 0 1.4mm; letter-spacing: -.01em; }}
  .sub {{ color: var(--muted); margin: 0; font-size: 8.4pt; }}
  h2 {{ font-size: 10.2pt; margin: 0 0 2mm; display: flex; align-items: baseline; gap: 2mm; }}
  h2 .n {{ color: var(--accent); }}
  h2 .aside {{ font-weight: 400; color: var(--muted); font-size: 7.8pt; margin-left: auto; }}
  .cards {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 3mm; }}
  .card {{ background: var(--soft); border-radius: 2mm; padding: 2.4mm 3mm; }}
  .card .big {{ font-size: 12pt; font-weight: 700; line-height: 1.12; margin-bottom: 1.1mm; }}
  .card p {{ margin: 0; color: #2b3a55; }}
  .proof {{ margin: 2mm 0 0; color: var(--muted); font-size: 7.8pt; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); border: 1px solid var(--rule); border-radius: 2mm; }}
  .kpi {{ padding: 2.2mm 3mm; border-left: 1px solid var(--rule); }}
  .kpi:first-child {{ border-left: 0; }}
  .kpi .v {{ font-size: 13pt; font-weight: 700; line-height: 1.15; }}
  .kpi .l {{ font-size: 7.6pt; color: var(--muted); }}
  .bars {{ margin-top: 2.4mm; display: grid; grid-template-columns: 22mm 1fr; row-gap: 1.6mm; align-items: center; }}
  .bars .lab {{ font-size: 7.8pt; color: var(--muted); }}
  .bar {{ display: flex; height: 5.4mm; border-radius: 1.4mm; overflow: hidden; font-size: 7.4pt; font-weight: 600; }}
  .bar div {{ display: flex; align-items: center; padding: 0 2mm; white-space: nowrap; color: #fff; }}
  .s1 {{ background: var(--ink); }} .s2 {{ background: #5b7aa6; }} .s3 {{ background: #c9d3e0; color: var(--ink) !important; }}
  .barnote {{ margin: 2mm 0 0; font-size: 7.8pt; color: var(--muted); }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ text-align: left; font-size: 7.2pt; text-transform: uppercase; letter-spacing: .06em; color: var(--muted);
        font-weight: 600; padding: 0 2mm 1.4mm; border-bottom: 1px solid var(--ink); }}
  th.num, td.num {{ text-align: right; white-space: nowrap; }}
  td {{ padding: 1.4mm 2mm; border-bottom: 1px solid var(--rule); vertical-align: top; }}
  td.prod {{ font-weight: 600; }}
  td.prod span {{ display: block; font-weight: 400; color: var(--muted); font-size: 7.6pt; margin-top: .4mm; }}
  .chip {{ display: inline-block; padding: .7mm 2.2mm; border-radius: 9mm; font-size: 7.4pt; white-space: nowrap; }}
  .chip.go {{ background: var(--go-bg); color: var(--go); }}
  .chip.warn {{ background: var(--warn-bg); color: var(--warn); }}
  .chip.stop {{ background: var(--stop-bg); color: var(--stop); }}
  .chip.muted {{ background: var(--grey-bg); color: var(--grey); }}
  .actions {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 3mm; }}
  .action {{ border-top: 3px solid var(--accent); padding-top: 2mm; }}
  .action b {{ display: block; font-size: 8.8pt; margin-bottom: .8mm; }}
  .action p {{ margin: 0; color: #2b3a55; }}
  .method {{ display: grid; grid-template-columns: 1fr 1fr; gap: 4mm; background: var(--soft);
             border-radius: 2mm; padding: 2.4mm 3mm; font-size: 7.4pt; color: #2b3a55; }}
  .method b {{ color: var(--ink); }}
  .method p {{ margin: 0; }}
  footer {{ margin-top: auto; border-top: 1px solid var(--rule); padding-top: 2mm; font-size: 6.9pt;
            color: var(--muted); display: flex; justify-content: space-between; gap: 6mm; }}
  footer .me {{ white-space: nowrap; color: var(--ink); font-weight: 600; }}
</style></head>
<body><div class="page">

<header>
  <p class="eyebrow">Sample profit check · demonstration on public data</p>
  <h1>Where this retailer's profit really comes from</h1>
  <p class="sub">A real UK online giftware retailer, {window}: {f['products']:,} products and
  {money(f['gross'], short=True)} of product sales. This is a demonstration on a public dataset, not client work.</p>
</header>

<section>
  <h2><span class="n">1</span> First, make the numbers trustworthy
    <span class="aside">{f['rows_total']:,} rows, every one accounted for</span></h2>
  <div class="cards">
    <div class="card"><div class="big">{money(f['overlap_value'])} counted twice</div>
      <p>The two yearly exports overlap: {f['overlap_from']:%-d} to {f['overlap_to']:%-d %B %Y} is in both.
      Combined as delivered, a whole week ({f['overlap_rows']:,} lines) is counted twice.</p></div>
    <div class="card"><div class="big">Only {pct(share_returns)} of credits were returns</div>
      <p>Of {money(f['credits_total'])} in credit notes this year, {money(f['credits_returns'])} were customer
      returns. The rest were mainly orders reversed the same day ({thousands(f['credits_same_day'])},
      including one order for {qty:,} units cancelled {minutes} minutes later), Amazon fees
      ({thousands(f['credits_amazon'])}) and manual adjustments ({thousands(f['credits_manual'])}).</p></div>
    <div class="card"><div class="big">{money(f['postage'])} of postage in the sales</div>
      <p>Postage charged to customers sits among the product lines. Left in, it inflates product
      sales by {pct(f['postage'] / f['gross'], 1)} and blurs what each product earns.</p></div>
  </div>
  <p class="proof">Every line is placed in exactly one category (sale, return, duplicate, same-day
  reversal, fee, postage, adjustment, write-off) and the totals reconcile to the penny.</p>
</section>

<section>
  <h2><span class="n">2</span> The year in four numbers</h2>
  <div class="kpis">
    <div class="kpi"><div class="v">{money(f['net'], short=True)}</div>
      <div class="l">Net product sales, after {money(f['returns'])} of returns ({pct(f['return_rate'], 1)})</div></div>
    <div class="kpi"><div class="v">{money(sum(fees.values()))}</div>
      <div class="l">Fees in the books: Amazon {money(fees['amazon_fee'])}, bank {money(fees['bank_charges'])},
      commission {money(fees['commission'])}</div></div>
    <div class="kpi"><div class="v">{money(f['profit'], short=True)}*</div>
      <div class="l">Estimated profit after product costs, fees and handling</div></div>
    <div class="kpi"><div class="v">{pct(f['top_share'])}</div>
      <div class="l">of that profit comes from the top 20% of products</div></div>
  </div>
  <div class="bars">
    <div class="lab">Products</div>
    <div class="bar"><div class="s1" style="width:20%">Top 20%</div><div class="s2" style="width:30%">Next 30%</div>
      <div class="s3" style="width:50%">Bottom half: {f['bottom_count']:,} products</div></div>
    <div class="lab">Profit</div>
    <div class="bar"><div class="s1" style="width:{f['top_share'] * 100:.1f}%">{pct(f['top_share'])}</div>
      <div class="s2" style="width:{f['middle_share'] * 100:.1f}%">{pct(f['middle_share'])}</div>
      <div class="s3" style="width:{max(f['bottom_share'] * 100, 6):.1f}%">{pct(f['bottom_share'], 1)}</div></div>
  </div>
  <p class="barnote">The bottom half of the range earns {pct(f['bottom_share'], 1)} of the profit but creates
  {pct(f['bottom_lines_share'], 1)} of all order lines to pick, pack and check.</p>
</section>

<section>
  <h2><span class="n">3</span> Five products, five decisions
    <span class="aside">Trend: last 6 months against the same 6 months a year earlier</span></h2>
  <table>
    <thead><tr><th>Product</th><th class="num">Net sales</th><th class="num">Returned</th>
      <th class="num">Trend</th><th class="num">Est. profit*</th><th>Decision</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</section>

<section>
  <h2><span class="n">4</span> Three decisions worth acting on</h2>
  <div class="actions">
    <div class="action"><b>Ask why the best earner is falling</b>
      <p>{escape(title_case(watch['description']))} earns the most but sold {abs(watch['growth']):.0%} less
      than in the same months last year, and {f['falling_top']} of the top earners are down a quarter or
      more. Check stock-outs, prices and listings.</p></div>
    <div class="action"><b>Fix returns before reordering</b>
      <p>{f['high_return_sellers']} products that sell above the median send back
      {pct(f['return_threshold'])} or more of what they sell, against a {pct(f['return_rate'], 1)} average;
      {escape(title_case(fix['description']))}: {pct(fix['return_rate'])}. Check quality, photos and
      descriptions.</p></div>
    <div class="action"><b>Prune the long tail</b>
      <p>Half the range ({f['bottom_count']:,} products) earns {pct(f['bottom_share'], 1)} of the profit but
      takes {pct(f['bottom_lines_share'], 1)} of the picking and packing. A smaller range keeps almost all
      the profit, with less work and stock.</p></div>
  </div>
</section>

<section class="method">
  <p><b>What is real.</b> Sales, returns, fees and trends come from the retailer's own records,
  cleaned and reconciled line by line. <b>*What is assumed,</b> because this file has no costs: product
  cost at {a.cost_of_goods_share:.0%} of net sales, £{a.cost_per_sales_line:.2f} handling per order line,
  £{a.cost_per_return_line:.2f} per returned line, fees shared in proportion to sales.</p>
  <p><b>With your cost prices, the assumed figures become real ones.</b> The decisions are robust: if product cost
  were 40% or 60% instead of 50%, only {f['changed_40']} to {f['changed_60']} of {f['products']:,}
  decisions would change. The full list of products and decisions comes as a spreadsheet.</p>
</section>

<footer><span>{escape(CREDIT)}</span><span class="me">{AUTHOR} · {WEBSITE}</span></footer>
</div></body></html>"""


# ---------------------------------------------------------------- outputs

def render(html_path, png_path, pdf_path) -> bool:
    """Render the HTML page to PNG and PDF with Playwright, if it is installed."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright not installed: wrote HTML only. "
              "For PNG and PDF: pip install playwright && playwright install chromium")
        return False
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:  # fall back to an installed Chrome
            browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=2)
        page.goto(html_path.resolve().as_uri())
        page.wait_for_load_state("networkidle")
        page.screenshot(path=str(png_path), full_page=False)
        page.pdf(path=str(pdf_path), format="A4", print_background=True,
                 margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
        browser.close()
    return True


def main() -> None:
    con = connect()
    products, fees = load_inputs(con)
    df = estimate(products, fees)
    figures = gather(con, df, products, fees)
    con.close()

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    html_path = REPORTS_DIR / "profit_check_sample.html"
    html_path.write_text(build_html(figures), encoding="utf-8")

    columns = ["stock_code", "description", "gross_sales", "returns_value", "return_rate",
               "net_sales", "units_sold", "sale_lines", "est_profit", "growth", "seasonal",
               "decision", "reason"]
    df[columns].round(4).to_csv(REPORTS_DIR / "product_decisions.csv", index=False)

    render(html_path, REPORTS_DIR / "profit_check_sample.png", REPORTS_DIR / "profit_check_sample.pdf")
    print(f"Wrote {html_path.name}, product_decisions.csv"
          f" ({len(df):,} products: {figures['counts']})")


if __name__ == "__main__":
    main()
