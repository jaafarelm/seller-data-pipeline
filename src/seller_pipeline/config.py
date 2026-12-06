"""Paths and the analysis window, in one place."""
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_FILE = PROJECT_ROOT / "data" / "raw" / "online_retail_II.xlsx"
INTERIM_DIR = PROJECT_ROOT / "data" / "interim"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
WAREHOUSE = PROJECT_ROOT / "data" / "warehouse.duckdb"
SQL_DIR = PROJECT_ROOT / "sql"
REPORTS_DIR = PROJECT_ROOT / "reports"


@dataclass(frozen=True)
class Window:
    """The 12 months the profit check covers, and the two 6-month periods used for trend.

    Dates are ISO strings. Starts are inclusive, ends are exclusive.
    The data ends on 9 December 2011, so the last full 12 months start on 10 December 2010.
    """

    start: str = "2010-12-10"
    end: str = "2011-12-10"
    recent_start: str = "2011-06-10"
    prior_start: str = "2010-06-10"
    prior_end: str = "2010-12-10"

    def as_sql_params(self) -> dict:
        return {
            "window_start": self.start,
            "window_end": self.end,
            "recent_start": self.recent_start,
            "prior_start": self.prior_start,
            "prior_end": self.prior_end,
        }


WINDOW = Window()
