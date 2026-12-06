"""Run the SQL layers in sql/ against a DuckDB connection."""
from pathlib import Path
from string import Template

import duckdb

from .config import SQL_DIR, WAREHOUSE, WINDOW, Window

LAYERS = ("01_staging.sql", "02_clean.sql", "03_marts.sql")


def connect(path: Path = WAREHOUSE) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(path))


def run_sql_file(con: duckdb.DuckDBPyConnection, path: Path, **params: str) -> None:
    """Fill in $placeholders and run every statement in the file."""
    sql = Template(path.read_text()).substitute(**params)
    con.execute(sql)


def build(con: duckdb.DuckDBPyConnection, interim_glob: str,
          window: Window = WINDOW, sql_dir: Path = SQL_DIR) -> None:
    """Staging, then clean, then marts. Safe to rerun: every table is replaced."""
    params = {"interim_glob": interim_glob, **window.as_sql_params()}
    for layer in LAYERS:
        run_sql_file(con, sql_dir / layer, **params)
