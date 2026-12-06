# Data

Rule: nothing in data/raw is ever edited. If something is wrong in the raw data, the fix lives in code and is written down in docs/cleaning_rules.md.

| Folder | What goes in it |
|---|---|
| raw/ | The original download, unchanged: online_retail_II.xlsx |
| interim/ | One Parquet file per Excel sheet, loaded as-is with the original column names |
| processed/ | Reconciliation results and any exception rows |
| warehouse.duckdb | The DuckDB database the SQL layers run in (created by the pipeline) |

None of these files are stored in git.

## Download

1. Go to https://archive.ics.uci.edu/dataset/502/online+retail+ii
2. Download the zip and extract online_retail_II.xlsx into data/raw/

The file has two sheets, "Year 2009-2010" and "Year 2010-2011", which overlap on 1 to 9 December 2010. The pipeline reads every sheet and removes the repeated rows (docs/cleaning_rules.md, rule 1).
