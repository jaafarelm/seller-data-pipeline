-- Layer 1: staging
-- Load the interim Parquet files (one per Excel sheet) into DuckDB as-is.
-- Only rename columns to snake_case and cast types. No rows removed, no values changed.
-- $interim_glob is filled in by seller_pipeline.warehouse before the file runs.

CREATE OR REPLACE TABLE staging_lines AS
SELECT
    CAST("Invoice" AS VARCHAR)                 AS invoice,
    CAST("StockCode" AS VARCHAR)               AS stock_code,
    CAST("Description" AS VARCHAR)             AS description,
    CAST("Quantity" AS BIGINT)                 AS quantity,
    CAST("InvoiceDate" AS TIMESTAMP)           AS invoice_ts,
    CAST("Price" AS DECIMAL(18, 3))            AS unit_price,
    CAST("Customer ID" AS BIGINT)              AS customer_id,
    CAST("Country" AS VARCHAR)                 AS country,
    CAST(source_sheet AS VARCHAR)              AS source_sheet,
    CAST(source_row AS BIGINT)                 AS source_row,
    CAST("Quantity" AS BIGINT) * CAST("Price" AS DECIMAL(18, 3)) AS line_value
FROM read_parquet('$interim_glob');
