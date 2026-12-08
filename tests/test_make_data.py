from src.tools import database as db

# Display fees as stated in docs_kb/04, 05 and 06 (AED per product per week).
DOC_DISPLAY_FEES = {"Sahara Mart": 2500.0, "Oasis Grocer": 1200.0, "Qwikstop": 400.0}


def test_row_counts():
    assert db.query("SELECT COUNT(*) AS n FROM products")["n"].iloc[0] == 6
    assert db.query("SELECT COUNT(*) AS n FROM retailers")["n"].iloc[0] == 3
    assert db.query("SELECT COUNT(*) AS n FROM sales")["n"].iloc[0] == 6 * 3 * 104


def test_discount_depth_within_limits():
    rows = db.query(
        "SELECT MIN(discount_depth) AS lo, MAX(discount_depth) AS hi FROM sales"
    )
    assert rows["lo"].iloc[0] >= 0
    assert rows["hi"].iloc[0] <= 0.60


def test_ramadan_weeks_present_and_uplift_real():
    counts = db.query("SELECT is_ramadan, COUNT(*) AS n FROM sales GROUP BY is_ramadan")
    assert set(counts["is_ramadan"]) == {0, 1}
    assert (counts.loc[counts["is_ramadan"] == 1, "n"].iloc[0]) > 0

    avg = db.query("SELECT is_ramadan, AVG(units_sold) AS avg_units FROM sales GROUP BY is_ramadan")
    ramadan_avg = avg.loc[avg["is_ramadan"] == 1, "avg_units"].iloc[0]
    normal_avg = avg.loc[avg["is_ramadan"] == 0, "avg_units"].iloc[0]
    assert ramadan_avg > normal_avg


def test_retailer_display_fees_match_the_docs():
    rows = db.query("SELECT name, display_fee_aed FROM retailers")
    fees = dict(zip(rows["name"], rows["display_fee_aed"]))
    assert fees == DOC_DISPLAY_FEES
