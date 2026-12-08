import pytest

from src.tools import database as db


def test_select_returns_rows():
    rows = db.query("SELECT COUNT(*) AS n FROM sales")
    assert rows["n"].iloc[0] == 6 * 3 * 104


def test_select_join_works():
    rows = db.query(
        "SELECT p.name, COUNT(*) AS n FROM sales s "
        "JOIN products p ON p.product_id = s.product_id GROUP BY p.name"
    )
    assert len(rows) == 6


@pytest.mark.parametrize(
    "bad_sql",
    [
        "DROP TABLE sales",
        "DELETE FROM sales",
        "UPDATE sales SET units_sold = 0",
        "INSERT INTO sales VALUES (1,1,1,'x',1,1,0,0,1,0)",
        "ATTACH DATABASE 'x' AS y",
        "PRAGMA table_info(sales)",
        "SELECT 1; DROP TABLE sales",
        "",
        "   ",
    ],
)
def test_non_select_rejected(bad_sql):
    with pytest.raises(db.QueryNotAllowed):
        db.query(bad_sql)
