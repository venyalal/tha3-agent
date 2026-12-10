"""Read-only SQL query tool over data/promo.db.

Only SELECT (and SELECT-only CTEs starting with WITH) statements are
allowed. Anything else -- INSERT, UPDATE, DELETE, DROP, ALTER, PRAGMA,
ATTACH, multiple statements -- raises QueryNotAllowed before the SQL
ever reaches sqlite. The connection is also opened in sqlite's own
read-only mode as a second line of defence.
"""

import os
import re
import sqlite3

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(HERE, "..", "..", "data", "promo.db")

_FORBIDDEN_WORDS = [
    "insert", "update", "delete", "drop", "alter", "create", "replace",
    "attach", "detach", "pragma", "vacuum", "reindex", "begin", "commit",
    "rollback",
]


class QueryNotAllowed(Exception):
    pass


# The tables and columns, as stated to the model in the Planner and Analyst prompts.
SCHEMA = (
    "products(product_id, name, category, list_price_aed, unit_cost_aed); "
    "retailers(retailer_id, name, channel, display_fee_aed); "
    "sales(sale_id, product_id, retailer_id, week_start_date, list_price_aed, unit_cost_aed, "
    "discount_depth, display_flag, units_sold, is_ramadan)"
)


def _check_select_only(sql):
    stripped = sql.strip()
    if not stripped:
        raise QueryNotAllowed("empty query")

    # allow exactly one trailing semicolon, reject multiple statements
    body = stripped[:-1] if stripped.endswith(";") else stripped
    if ";" in body:
        raise QueryNotAllowed("only a single statement is allowed")

    lowered = body.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise QueryNotAllowed("only SELECT statements are allowed")

    for word in _FORBIDDEN_WORDS:
        if re.search(rf"\b{word}\b", lowered):
            raise QueryNotAllowed(f"'{word}' is not allowed in a query")

    return body


def query(sql, db_path=DEFAULT_DB_PATH):
    """Run a read-only SELECT query and return the result as a DataFrame."""
    safe_sql = _check_select_only(sql)
    uri = f"file:{os.path.abspath(db_path)}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        return pd.read_sql_query(safe_sql, con)
    finally:
        con.close()
