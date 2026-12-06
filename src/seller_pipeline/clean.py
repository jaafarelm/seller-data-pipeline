"""Step 2: interim Parquet -> classified tables in DuckDB.

Runs the SQL files in sql/ in order against data/warehouse.duckdb.
Every rule applied here is written in docs/cleaning_rules.md.

Rows are never silently deleted. Each row ends up in exactly one category:
duplicate, non_product, cancellation, write_off, zero_price, sale or exception.
"""
from .config import INTERIM_DIR
from .warehouse import build, connect


def main() -> None:
    con = connect()
    build(con, str(INTERIM_DIR / "*.parquet"))
    summary = con.execute(
        "SELECT category, SUM(row_count) AS rows, SUM(value) AS value "
        "FROM mart_reconciliation GROUP BY category ORDER BY rows DESC"
    ).fetchall()
    for category, rows, value in summary:
        print(f"{category:<13} {rows:>10,} rows   £{value:>15,.2f}")
    con.close()


if __name__ == "__main__":
    main()
