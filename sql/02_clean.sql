-- Layer 2: clean
-- Put every staged row into exactly one category, in this order of precedence
-- (the reasoning for each rule is in docs/cleaning_rules.md):
--   1. duplicate       an exact copy of an earlier row (all source columns identical)
--   2. reversed_entry  a product line cancelled the same day it was entered (both lines),
--                      or reversed within a day by a manual credit of exactly its value
--   3. non_product     postage, fees, manual adjustments, discounts, bad debt, vouchers, tests
--   4. cancellation    a product line on an invoice starting with "C" (a real return)
--   5. write_off       a product line with negative quantity that is not a cancellation
--   6. zero_price      a product line with price 0
--   7. sale            a product line with positive quantity and positive price
--   8. exception       anything else (should be empty; reconcile.py checks it)

CREATE OR REPLACE TABLE non_product_codes AS
SELECT * FROM (VALUES
    ('POST',         'postage_income'),
    ('DOT',          'postage_income'),
    ('C2',           'postage_income'),
    ('M',            'manual_adjustment'),
    ('m',            'manual_adjustment'),
    ('ADJUST',       'manual_adjustment'),
    ('ADJUST2',      'manual_adjustment'),
    ('D',            'discount'),
    ('S',            'samples'),
    ('AMAZONFEE',    'amazon_fee'),
    ('BANK CHARGES', 'bank_charges'),
    ('CRUK',         'commission'),
    ('B',            'bad_debt'),
    ('GIFT',         'gift_voucher'),
    ('TEST001',      'test'),
    ('TEST002',      'test')
) AS t(stock_code, non_product_type);

CREATE OR REPLACE TABLE classified_lines AS
WITH numbered AS (
    SELECT
        s.*,
        ROW_NUMBER() OVER w                AS copy_no,
        FIRST_VALUE(s.source_sheet) OVER w AS first_copy_sheet
    FROM staging_lines AS s
    WINDOW w AS (
        PARTITION BY invoice, stock_code, description, quantity,
                     invoice_ts, unit_price, customer_id, country
        ORDER BY source_sheet, source_row
    )
),
typed AS (
    SELECT
        n.*,
        COALESCE(
            np.non_product_type,
            CASE WHEN n.stock_code LIKE 'gift\_%' ESCAPE '\' THEN 'gift_voucher' END
        ) AS non_product_type
    FROM numbered AS n
    LEFT JOIN non_product_codes AS np USING (stock_code)
),
originals AS (
    SELECT * FROM typed WHERE copy_no = 1
),
-- Same-day cancellations: the nth sale of a product to a customer on a day is paired
-- with the nth cancellation of the same product, quantity and price that day.
day_sales AS (
    SELECT source_sheet, source_row, customer_id, stock_code, quantity AS qty, unit_price,
           invoice_ts, CAST(invoice_ts AS DATE) AS day,
           ROW_NUMBER() OVER (PARTITION BY customer_id, stock_code, quantity, unit_price,
                              CAST(invoice_ts AS DATE)
                              ORDER BY invoice_ts, source_sheet, source_row) AS nth
    FROM originals
    WHERE non_product_type IS NULL AND invoice NOT LIKE 'C%'
      AND quantity > 0 AND unit_price > 0 AND customer_id IS NOT NULL
),
day_cancels AS (
    SELECT source_sheet, source_row, customer_id, stock_code, -quantity AS qty, unit_price,
           invoice_ts, CAST(invoice_ts AS DATE) AS day,
           ROW_NUMBER() OVER (PARTITION BY customer_id, stock_code, quantity, unit_price,
                              CAST(invoice_ts AS DATE)
                              ORDER BY invoice_ts, source_sheet, source_row) AS nth
    FROM originals
    WHERE non_product_type IS NULL AND invoice LIKE 'C%' AND customer_id IS NOT NULL
),
same_day_pairs AS (
    SELECT s.source_sheet AS sale_sheet, s.source_row AS sale_row,
           c.source_sheet AS cancel_sheet, c.source_row AS cancel_row
    FROM day_sales AS s
    JOIN day_cancels AS c
      ON  s.customer_id = c.customer_id AND s.stock_code = c.stock_code
      AND s.qty = c.qty AND s.unit_price = c.unit_price
      AND s.day = c.day AND s.nth = c.nth
    WHERE c.invoice_ts >= s.invoice_ts
),
-- Manual credits ("M", quantity -1) that reverse one product line of exactly the same value.
manual_pairs AS (
    SELECT s.source_sheet AS sale_sheet, s.source_row AS sale_row,
           m.source_sheet AS cancel_sheet, m.source_row AS cancel_row
    FROM originals AS m
    JOIN originals AS s
      ON  s.customer_id = m.customer_id
      AND s.line_value = m.unit_price
      AND m.invoice_ts >= s.invoice_ts
      AND m.invoice_ts <  s.invoice_ts + INTERVAL 1 DAY
    WHERE m.non_product_type = 'manual_adjustment' AND m.invoice LIKE 'C%' AND m.quantity = -1
      AND s.non_product_type IS NULL AND s.invoice NOT LIKE 'C%'
      AND s.quantity > 0 AND s.unit_price > 0
    QUALIFY ROW_NUMBER() OVER (PARTITION BY m.source_sheet, m.source_row
                               ORDER BY s.invoice_ts DESC, s.source_row DESC) = 1
),
reversed AS (
    SELECT sale_sheet AS sheet, sale_row AS row_no, 'cancelled_same_day' AS how FROM same_day_pairs
    UNION ALL
    SELECT cancel_sheet, cancel_row, 'cancelled_same_day' FROM same_day_pairs
    UNION ALL
    SELECT sale_sheet, sale_row, 'reversed_by_manual_credit' FROM manual_pairs
    UNION ALL
    SELECT cancel_sheet, cancel_row, 'reversed_by_manual_credit' FROM manual_pairs
),
reversed_rows AS (
    SELECT sheet, row_no, MIN(how) AS how FROM reversed GROUP BY sheet, row_no
)
SELECT
    t.invoice, t.stock_code, t.description, t.quantity, t.invoice_ts, t.unit_price,
    t.customer_id, t.country, t.source_sheet, t.source_row, t.line_value,
    CASE
        WHEN t.copy_no > 1                          THEN 'duplicate'
        WHEN r.how IS NOT NULL                      THEN 'reversed_entry'
        WHEN t.non_product_type IS NOT NULL         THEN 'non_product'
        WHEN t.invoice LIKE 'C%'                    THEN 'cancellation'
        WHEN t.quantity < 0                         THEN 'write_off'
        WHEN t.unit_price = 0                       THEN 'zero_price'
        WHEN t.quantity > 0 AND t.unit_price > 0    THEN 'sale'
        ELSE 'exception'
    END AS category,
    CASE
        WHEN t.copy_no > 1 AND t.first_copy_sheet <> t.source_sheet THEN 'repeated_across_sheets'
        WHEN t.copy_no > 1                          THEN 'repeated_within_sheet'
        WHEN r.how IS NOT NULL                      THEN r.how
        WHEN t.non_product_type IS NOT NULL         THEN t.non_product_type
        ELSE NULL
    END AS detail
FROM typed AS t
LEFT JOIN reversed_rows AS r
  ON r.sheet = t.source_sheet AND r.row_no = t.source_row;
