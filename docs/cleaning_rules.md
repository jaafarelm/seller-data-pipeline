# Cleaning rules

Every rule says what it catches, how many rows and how much value it affects, and why.
Figures are for the whole file: 1 December 2009 to 9 December 2011, 1,067,371 rows, raw total £19,287,250.57.
Rules apply in this order; each row lands in exactly one category (see `sql/02_clean.sql`).

| # | Rule | How it is detected | Rows | Value (£) | Decision and reason |
|---|---|---|---|---|---|
| 1 | Repeated across sheets | Row identical in every source column to a row in an earlier sheet | 22,523 | 377,488.45 | Excluded. The two yearly sheets overlap on 1 to 9 December 2010, so a naive merge counts that week twice. |
| 2 | Exact duplicate within a sheet | Row identical in every source column to an earlier row in the same sheet | 11,812 | 54,228.42 | Excluded. Some could be the same item entered twice on purpose; the value is shown so a seller can confirm. |
| 3 | Cancelled the same day | A product line and a later "C" line for the same customer, product, quantity and price on the same day, paired one to one | 2,422 (1,211 pairs) | 0.00 | Both lines excluded: the order never shipped, so it is neither a sale nor a return. Includes 80,995 units (£168,469.60) cancelled 12 minutes later and 74,215 units (£77,183.60) cancelled 16 minutes later. |
| 4 | Reversed by a manual credit | A product line reversed within a day by a manual credit ("M", quantity -1) of exactly its value, same customer | 8 (4 pairs) | 0.00 | Both lines excluded. Example: 60 units of Picnic Basket Wicker 60 Pieces at £649.50 each (£38,970), entered and credited three minutes later. |
| 5 | Non-product line | Stock code in the list below | 5,796 | -32,885.37 | Kept out of product figures and reported as business-level items. |
| 6 | Customer return | Product line on an invoice starting with "C", not caught by rules 3 or 4 | 16,704 | -377,650.52 | Counted as a return of that product. |
| 7 | Stock write-off | Negative quantity on an invoice that does not start with "C". All at price 0; notes include "check", "damaged", "missing" and "sold as set on dotcom" | 3,392 | 0.00 | Kept separate: stock movements, not sales or returns. Valuing them needs product costs. |
| 8 | Zero price | Price 0 with a positive quantity | 2,572 | 0.00 | Kept separate: not revenue. |
| 9 | Sale | Positive quantity, positive price | 1,002,142 | 19,266,069.59 | The basis of every product figure. |
| 10 | Exception | Anything else | 0 | 0.00 | Must stay empty; `reconcile.py` fails if it is not. |
| | **Total** | | **1,067,371** | **19,287,250.57** | Equals the raw file, to the penny. |

## Non-product codes (rule 5)

| Type | Stock codes | Rows | Value (£) |
|---|---|---|---|
| Postage charged to customers | POST, DOT, C2 | 3,788 | 433,410.51 |
| Amazon fees | AMAZONFEE | 36 | -221,520.50 |
| Bad debt | B | 6 | -147,614.08 |
| Manual adjustments | M, m, ADJUST, ADJUST2 | 1,458 | -36,764.99 |
| Bank charges | BANK CHARGES | 100 | -35,482.25 |
| Discounts | D | 173 | -12,879.63 |
| Commission | CRUK | 16 | -7,933.43 |
| Samples | S | 101 | -5,991.11 |
| Gift vouchers | GIFT, gift_0001_* | 101 | 1,686.61 |
| Test products | TEST001, TEST002 | 17 | 203.50 |

## Not a rule: missing customer IDs

About 23% of lines have no customer ID. They are kept in every sales total. They are only left out of the same-day pairing in rule 3, which needs a customer to match on.
