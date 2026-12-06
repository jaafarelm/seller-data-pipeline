# Profit check: a worked example on real UK online retail data

[![tests](https://github.com/jaafarelm/seller-data-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/jaafarelm/seller-data-pipeline/actions/workflows/tests.yml)

Which products actually make money once returns, fees and handling are counted, and what should the seller do about each one?

This repository answers that for a real UK online giftware retailer, using two years of its public sales records (1,067,371 lines), and turns the answer into a one-page report. It is a demonstration on public data, not client work.

<img src="reports/profit_check_sample.png" alt="One-page profit check report" width="640">

[Open the report as a PDF](reports/profit_check_sample.pdf)

## What it found

- **£377,488 of sales counted twice.** The two yearly exports overlap on 1 to 9 December 2010, so a simple merge counts that week twice.
- **Only 23% of credit notes were returns.** Of £835,448 in credit notes over the last 12 months, £188,528 were customer returns. The rest were mainly orders reversed the same day (one for 80,995 units, cancelled 12 minutes later), Amazon fees and manual adjustments.
- **Postage hides among the products.** £264,516 of postage income sits in the product lines and would inflate product sales by 2.8%.
- **Profit is concentrated.** The top 20% of products earn 79% of estimated profit. The bottom half earns 3.7% of it but creates 10.6% of the order lines to pick, pack and check.
- **The best earners are slipping.** Regency Cakestand 3 Tier, the biggest earner, is down 46% on the same six months a year earlier; White Hanging Heart T-Light Holder, the third, is down 42%.

Every finding, with its evidence, is in [docs/findings_log.md](docs/findings_log.md).

## Why the cleaning comes first

A seller's export mixes sales with things that are not sales. Each of the 1,067,371 lines is put into exactly one category:

| Category | Lines | Value |
|---|---:|---:|
| Sale | 1,002,142 | £19,266,069.59 |
| Duplicate (overlap week and repeated lines) | 34,335 | £431,716.87 |
| Customer return | 16,704 | -£377,650.52 |
| Non-product (postage, fees, adjustments, bad debt, samples, tests) | 5,796 | -£32,885.37 |
| Stock write-off | 3,392 | £0.00 |
| Zero price | 2,572 | £0.00 |
| Order reversed within a day (both lines) | 2,430 | £0.00 |
| Exception | 0 | £0.00 |
| **Total** | **1,067,371** | **£19,287,250.57** |

The total equals the raw file to the penny, and a rebuild gives an identical result. Every rule, how it is detected and why, is in [docs/cleaning_rules.md](docs/cleaning_rules.md).

## How the decisions are made

Estimated profit per product = net sales - cost of goods - share of fees - handling.

| Input | Value used | Real or assumed |
|---|---|---|
| Sales, returns, fees, trends | From the data | Real |
| Cost of goods | 50% of net sales | Assumed: the data has no product costs |
| Handling | £0.40 per sales line, £1.00 per return line | Assumed |
| Fees (Amazon, bank, commission) | Shared out in proportion to net sales | Real total, assumed split |

Each product gets one decision. The rules are applied in this order:

1. **Review**: estimated profit is zero or negative.
2. **Fix first**: at least 10% of sales returned (and at least twice the business average), with sales at or above the median.
3. **Reorder**: in the top 20% by profit and up at least 10% on the same six months a year earlier. Christmas lines (60% or more of sales in September to December) are marked "order for next season".
4. **Watch**: in the top 20% by profit and down 25% or more.
5. **Review**: in the bottom half by profit.
6. **Keep**: everything else.

A trend is only calculated when the earlier six months had at least £200 of sales.

Result for 3,876 products: Review 1,934, Keep 1,501, Watch 214, Reorder 163, Fix first 64. With cost of goods at 40% or 60% instead of 50%, only 9 or 14 decisions change.

All assumptions live in one place, the `Assumptions` class in [src/seller_pipeline/profit.py](src/seller_pipeline/profit.py).

## Run it

```bash
git clone https://github.com/jaafarelm/seller-data-pipeline.git
cd seller-data-pipeline
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Download `online_retail_II.xlsx` into `data/raw/` (link in [data/README.md](data/README.md)), then run every step:

```bash
PYTHONPATH=src python -m seller_pipeline
```

On Windows PowerShell, set the path first with `$env:PYTHONPATH="src"`.

The full run takes about a minute, most of it reading the Excel file. The steps can also be run one at a time:

```bash
PYTHONPATH=src python -m seller_pipeline.ingest      # Excel -> one Parquet file per sheet
PYTHONPATH=src python -m seller_pipeline.clean       # DuckDB SQL layers: staging, clean, marts
PYTHONPATH=src python -m seller_pipeline.reconcile   # checks; exits with an error if any fails
PYTHONPATH=src python -m seller_pipeline.report      # profit estimate, decisions, report
```

Outputs:

- `reports/profit_check_sample.html`, plus `.png` and `.pdf` when Playwright is installed (`pip install playwright`, then `playwright install chromium`)
- `reports/product_decisions.csv`: every product with its figures, decision and reason
- `data/processed/reconciliation_checks.json` and `exceptions.parquet`

## Tests

```bash
PYTHONPATH=src python -m pytest -q
```

17 tests run on a small hand-made dataset that contains one of every problem: an overlap duplicate, a repeated line, a real return, a same-day cancellation, a manual-credit reversal, postage, an Amazon fee, a write-off and a zero-price line. They check that every line lands in exactly one category, that totals reconcile, that a rebuild is identical, that fees come only from the reporting window, that write-off notes never become product names, and that the profit arithmetic and decision rules behave as described above. GitHub Actions runs them on every push.

## Layout

```
src/seller_pipeline/   config, ingest, warehouse, clean, reconcile, profit, report
sql/                   DuckDB layers: 01_staging, 02_clean, 03_marts
tests/                 reconciliation and profit tests on a hand-made dataset
docs/                  cleaning rules with counts, findings log
reports/               the generated report
notebooks/             first exploration, not part of the pipeline
data/                  raw, interim, processed (not stored in git)
```

## Limits

- The data has no product costs or advertising spend, so profit is an estimate built on the stated assumptions. With a seller's own records, those figures come from their books and ad accounts.
- Many of this retailer's customers are wholesalers, so orders are larger than in a typical consumer shop.
- A fall in sales can come from a stock-out or a price change. "Watch" means find out why, not drop the product.
- Fees are shared out by sales value. A seller's marketplace reports allow an exact split per product.

## Data

UCI Online Retail II: real transactions of a UK online retailer, 1 December 2009 to 9 December 2011. Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D. Licensed under CC BY 4.0; see [DATA_LICENSES.md](DATA_LICENSES.md). The raw file is not stored in this repository.

## Author

Jaafar Elmasbahy, data scientist. [jaafarelm.github.io](https://jaafarelm.github.io)
