-- Layer 3: marts
-- Tables the reconciliation and the report read.
-- $window_start / $window_end: the 12 months analysed (inclusive start, exclusive end).
-- $recent_start / $prior_start / $prior_end: the last 6 months and the same 6 months a year earlier.

-- Every category, with rows and value, over the whole file.
CREATE OR REPLACE TABLE mart_reconciliation AS
SELECT category, COALESCE(detail, '') AS detail,
       COUNT(*)                        AS row_count,
       SUM(line_value)                 AS value
FROM classified_lines
GROUP BY ALL
ORDER BY category, detail;

-- Business-level lines (fees, postage, adjustments) inside the analysis window.
CREATE OR REPLACE TABLE mart_window_non_product AS
SELECT detail AS non_product_type,
       COUNT(*)        AS row_count,
       SUM(line_value) AS value
FROM classified_lines
WHERE category = 'non_product'
  AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
GROUP BY ALL;

-- One row per product, for the analysis window.
CREATE OR REPLACE TABLE mart_product AS
WITH lines AS (
    SELECT * FROM classified_lines
    WHERE category IN ('sale', 'cancellation', 'write_off')
),
-- Product name: the description used most often on sale lines (write-off notes such as
-- "damaged" must never become a name); ties go to the most recent, then alphabetical,
-- so every run gives the same name.
names AS (
    SELECT stock_code, description
    FROM (
        SELECT stock_code, description,
               COUNT(*) FILTER (WHERE category = 'sale') AS sale_uses,
               COUNT(*)                                  AS uses,
               MAX(invoice_ts)                           AS last_used
        FROM lines WHERE description IS NOT NULL
        GROUP BY stock_code, description
    )
    QUALIFY ROW_NUMBER() OVER (PARTITION BY stock_code
                               ORDER BY sale_uses DESC, uses DESC, last_used DESC, description) = 1
)
SELECT
    l.stock_code,
    ANY_VALUE(n.description) AS description,
    SUM(CASE WHEN category = 'sale' AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
             THEN line_value ELSE 0 END)                                AS gross_sales,
    SUM(CASE WHEN category = 'sale' AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
             THEN quantity ELSE 0 END)                                  AS units_sold,
    COUNT(CASE WHEN category = 'sale' AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
               THEN 1 END)                                              AS sale_lines,
    -SUM(CASE WHEN category = 'cancellation' AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
              THEN line_value ELSE 0 END)                               AS returns_value,
    COUNT(CASE WHEN category = 'cancellation' AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
               THEN 1 END)                                              AS return_lines,
    -SUM(CASE WHEN category = 'write_off' AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
              THEN quantity ELSE 0 END)                                 AS units_written_off,
    SUM(CASE WHEN category = 'sale' AND invoice_ts >= TIMESTAMP '$recent_start' AND invoice_ts < TIMESTAMP '$window_end'
             THEN line_value ELSE 0 END)                                AS sales_recent_6m,
    SUM(CASE WHEN category = 'sale' AND invoice_ts >= TIMESTAMP '$prior_start' AND invoice_ts < TIMESTAMP '$prior_end'
             THEN line_value ELSE 0 END)                                AS sales_prior_6m,
    SUM(CASE WHEN category = 'sale' AND invoice_ts >= TIMESTAMP '$window_start' AND invoice_ts < TIMESTAMP '$window_end'
             AND MONTH(invoice_ts) IN (9, 10, 11, 12)
             THEN line_value ELSE 0 END)                                AS sales_sep_to_dec,
    MAX(CASE WHEN category = 'sale' THEN invoice_ts END)                AS last_sale_ts
FROM lines AS l
LEFT JOIN names AS n USING (stock_code)
GROUP BY l.stock_code
ORDER BY l.stock_code;

-- Monthly totals for the report.
CREATE OR REPLACE TABLE mart_monthly AS
SELECT DATE_TRUNC('month', invoice_ts) AS month,
       SUM(CASE WHEN category = 'sale' THEN line_value ELSE 0 END)          AS gross_sales,
       -SUM(CASE WHEN category = 'cancellation' THEN line_value ELSE 0 END) AS returns_value
FROM classified_lines
GROUP BY ALL
ORDER BY month;
