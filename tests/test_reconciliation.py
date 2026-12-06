"""Tests that prove the numbers: nothing lost, nothing counted twice, every trap caught."""
from conftest import FIXTURE_WINDOW, SHEET_1, SHEET_2
from seller_pipeline.reconcile import fingerprint, run_checks
from seller_pipeline.warehouse import build

CATEGORIES = {"duplicate", "reversed_entry", "non_product", "cancellation",
              "write_off", "zero_price", "sale", "exception"}


def category_of(con, invoice, stock_code=None):
    sql = "SELECT category FROM classified_lines WHERE invoice = ?"
    params = [invoice]
    if stock_code:
        sql += " AND stock_code = ?"
        params.append(stock_code)
    return [row[0] for row in con.execute(sql + " ORDER BY source_sheet, source_row", params).fetchall()]


def test_every_row_is_accounted_for(warehouse):
    con, _ = warehouse
    checks = run_checks(con)
    assert checks["rows_in"] == len(SHEET_1) + len(SHEET_2)
    assert checks["rows_reconcile"]


def test_value_reconciles_to_raw_total(warehouse):
    con, _ = warehouse
    checks = run_checks(con)
    assert checks["value_reconciles"]
    assert checks["value_in"] == checks["value_out"]


def test_each_row_has_exactly_one_category(warehouse):
    con, _ = warehouse
    found = {row[0] for row in con.execute("SELECT DISTINCT category FROM classified_lines").fetchall()}
    assert found <= CATEGORIES
    checks = run_checks(con)
    assert checks["rows_without_category"] == 0
    assert checks["exception_rows"] == 0


def test_rerun_gives_identical_results(warehouse):
    con, interim_glob = warehouse
    before = fingerprint(con)
    build(con, interim_glob, window=FIXTURE_WINDOW)
    assert fingerprint(con) == before


def test_overlapping_sheets_are_not_double_counted(warehouse):
    con, _ = warehouse
    assert category_of(con, "500003") == ["sale", "duplicate"]
    detail = con.execute("SELECT detail FROM classified_lines WHERE invoice = '500003' "
                         "AND category = 'duplicate'").fetchone()[0]
    assert detail == "repeated_across_sheets"


def test_exact_duplicate_within_a_sheet_is_flagged(warehouse):
    con, _ = warehouse
    assert category_of(con, "500010") == ["sale", "duplicate"]


def test_same_day_cancellation_is_not_a_return(warehouse):
    con, _ = warehouse
    assert category_of(con, "500013") == ["reversed_entry"]
    assert category_of(con, "C500014") == ["reversed_entry"]


def test_manual_credit_reversal_is_paired(warehouse):
    con, _ = warehouse
    assert category_of(con, "500015") == ["reversed_entry"]
    assert category_of(con, "C500016") == ["reversed_entry"]


def test_reversed_entries_net_to_zero(warehouse):
    con, _ = warehouse
    total = con.execute("SELECT SUM(line_value) FROM classified_lines "
                        "WHERE category = 'reversed_entry'").fetchone()[0]
    assert total == 0


def test_real_return_stays_a_return(warehouse):
    con, _ = warehouse
    assert category_of(con, "C500012") == ["cancellation"]


def test_fees_and_postage_are_not_products(warehouse):
    con, _ = warehouse
    assert category_of(con, "C500018") == ["non_product"]
    assert category_of(con, "500017") == ["non_product"]


def test_write_offs_and_zero_prices_are_separated(warehouse):
    con, _ = warehouse
    assert category_of(con, "500019") == ["write_off"]
    assert category_of(con, "500020") == ["zero_price"]
