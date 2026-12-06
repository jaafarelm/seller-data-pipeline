"""Step 3: prove the numbers before anyone reads a report.

Checks (each one is also a test in tests/):
1. Row accounting: rows in staging == rows across all categories. Nothing lost, nothing counted twice.
2. Value accounting: staging total == total across all categories, to the penny.
3. One category per row: every source row appears once, with a category.
4. No unexplained rows: the exception category is empty.
5. Repeatability: rebuilding gives an identical fingerprint.

Also reports how many cancellations match an earlier sale of the same product
to the same customer, which shows how far "cancellations" behave like returns.
"""
import json

import duckdb

from .config import INTERIM_DIR, PROCESSED_DIR
from .warehouse import build, connect

FINGERPRINT_COLUMNS = (
    "source_sheet, source_row, category, COALESCE(detail, ''), "
    "CAST(line_value AS VARCHAR)"
)


def fingerprint(con: duckdb.DuckDBPyConnection, table: str = "classified_lines") -> str:
    """An order-independent fingerprint of a table: row count plus a sum of row hashes."""
    rows, total = con.execute(
        f"SELECT COUNT(*), SUM(hash({FINGERPRINT_COLUMNS})) FROM {table}"
    ).fetchone()
    return f"{rows}:{total}"


def run_checks(con: duckdb.DuckDBPyConnection) -> dict:
    staged_rows, staged_value = con.execute(
        "SELECT COUNT(*), SUM(line_value) FROM staging_lines").fetchone()
    out_rows, out_value = con.execute(
        "SELECT COUNT(*), SUM(line_value) FROM classified_lines").fetchone()
    distinct_rows, missing_category = con.execute(
        "SELECT COUNT(DISTINCT (source_sheet, source_row)), COUNT(*) FILTER (WHERE category IS NULL) "
        "FROM classified_lines").fetchone()
    exceptions = con.execute(
        "SELECT COUNT(*) FROM classified_lines WHERE category = 'exception'").fetchone()[0]
    matched, cancellations = con.execute("""
        SELECT COUNT(*) FILTER (WHERE EXISTS (
                   SELECT 1 FROM classified_lines s
                   WHERE s.category = 'sale' AND s.customer_id = c.customer_id
                     AND s.stock_code = c.stock_code AND s.invoice_ts <= c.invoice_ts)),
               COUNT(*)
        FROM classified_lines c WHERE c.category = 'cancellation'
    """).fetchone()
    return {
        "rows_in": staged_rows,
        "rows_out": out_rows,
        "rows_reconcile": staged_rows == out_rows == distinct_rows,
        "value_in": str(staged_value),
        "value_out": str(out_value),
        "value_reconciles": staged_value == out_value,
        "rows_without_category": missing_category,
        "exception_rows": exceptions,
        "cancellations": cancellations,
        "cancellations_matching_an_earlier_sale": matched,
        "fingerprint": fingerprint(con),
    }


def check_repeatability(con: duckdb.DuckDBPyConnection, interim_glob: str) -> bool:
    before = fingerprint(con)
    build(con, interim_glob)
    return fingerprint(con) == before


def main() -> None:
    con = connect()
    interim_glob = str(INTERIM_DIR / "*.parquet")
    build(con, interim_glob)
    results = run_checks(con)
    results["rebuild_identical"] = check_repeatability(con, interim_glob)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    con.execute(
        f"COPY (SELECT * FROM classified_lines WHERE category = 'exception') "
        f"TO '{PROCESSED_DIR / 'exceptions.parquet'}' (FORMAT PARQUET)"
    )
    (PROCESSED_DIR / "reconciliation_checks.json").write_text(json.dumps(results, indent=2))
    for key, value in results.items():
        print(f"{key:<40} {value}")
    passed = all([results["rows_reconcile"], results["value_reconciles"],
                  results["rows_without_category"] == 0, results["exception_rows"] == 0,
                  results["rebuild_identical"]])
    print("ALL CHECKS PASSED" if passed else "SOME CHECKS FAILED")
    con.close()
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
