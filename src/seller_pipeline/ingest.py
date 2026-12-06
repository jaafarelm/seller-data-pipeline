"""Step 1: raw Excel -> interim Parquet, unchanged.

Every row and column is kept exactly as delivered. Two columns are added so any
number in the report can be traced back to the original file:
- source_sheet: the Excel sheet the row came from
- source_row:   the row number in that sheet (row 1 is the header)
"""
from pathlib import Path

import pandas as pd

from .config import INTERIM_DIR, RAW_FILE

DTYPES = {"Invoice": str, "StockCode": str, "Description": str, "Country": str}


def read_sheets(path: Path = RAW_FILE) -> dict[str, pd.DataFrame]:
    """Read every sheet of the workbook and tag each row with its origin."""
    sheets = pd.read_excel(path, sheet_name=None, dtype=DTYPES)
    tagged = {}
    for name, frame in sheets.items():
        frame = frame.copy()
        frame["source_sheet"] = name
        frame["source_row"] = range(2, len(frame) + 2)
        tagged[name] = frame
    return tagged


def write_interim(sheets: dict[str, pd.DataFrame], folder: Path = INTERIM_DIR) -> list[Path]:
    """Write one Parquet file per sheet. Returns the paths written."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, frame in sheets.items():
        path = folder / (name.lower().replace(" ", "_") + ".parquet")
        frame.to_parquet(path, index=False)
        paths.append(path)
    return paths


def describe(sheets: dict[str, pd.DataFrame]) -> None:
    """Print the counts you compare against the source before going further."""
    columns = {name: tuple(frame.columns) for name, frame in sheets.items()}
    same_columns = len(set(columns.values())) == 1
    total = 0
    for name, frame in sheets.items():
        total += len(frame)
        print(f"{name}: {len(frame):,} rows, "
              f"{frame['InvoiceDate'].min():%d %b %Y} to {frame['InvoiceDate'].max():%d %b %Y}")
    print(f"Total: {total:,} rows. Same columns in every sheet: {same_columns}")
    frames = list(sheets.values())
    for first, second in zip(frames, frames[1:]):
        overlap_start = second["InvoiceDate"].min()
        overlap_end = first["InvoiceDate"].max()
        if overlap_start <= overlap_end:
            print(f"Warning: consecutive sheets overlap from {overlap_start:%d %b %Y} "
                  f"to {overlap_end:%d %b %Y}. The clean step handles the repeated rows.")


def main() -> None:
    sheets = read_sheets()
    describe(sheets)
    for path in write_interim(sheets):
        print(f"Wrote {path.relative_to(INTERIM_DIR.parents[1])}")


if __name__ == "__main__":
    main()
