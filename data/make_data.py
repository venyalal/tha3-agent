"""Generate synthetic sales data for the Cocoa Dune promo planner demo.

Everything here is invented. No real company, product or retailer data is used.

Run: python data/make_data.py
Writes: data/promo.db (products, retailers, sales tables)
        data/truth.json (the elasticities and lifts used to generate the
        data -- the app must never read this file; it exists only so we
        can check, during development, how close the fitted elasticity
        in src/tools/simulator.py comes to the number actually used).
"""

import json
import os
import sqlite3
from datetime import date, timedelta

import numpy as np

SEED = 42
N_WEEKS = 104
FIRST_WEEK = date(2023, 1, 2)  # a Monday

# Real public Ramadan date ranges (Gregorian calendar, not company data).
RAMADAN_RANGES = [
    (date(2023, 3, 23), date(2023, 4, 20)),
    (date(2024, 3, 11), date(2024, 4, 9)),
]

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "promo.db")
TRUTH_PATH = os.path.join(HERE, "truth.json")

RETAILERS = [
    {"name": "Sahara Mart", "channel": "hypermarket", "size_mult": 1.6, "display_fee_aed": 2500.0},
    {"name": "Oasis Grocer", "channel": "supermarket", "size_mult": 1.0, "display_fee_aed": 1200.0},
    {"name": "Qwikstop", "channel": "convenience", "size_mult": 0.5, "display_fee_aed": 400.0},
]

# base_weekly_units is the demand at Oasis Grocer (size_mult == 1.0) with no
# discount, no display and outside Ramadan.
PRODUCTS = [
    {
        "name": "Cocoa Dune Dark 70% 100g",
        "category": "Dark",
        "list_price_aed": 12.00,
        "unit_cost_aed": 6.00,
        "base_weekly_units": 400,
        "elasticity": -1.8,
        "display_lift": 1.25,
        "ramadan_lift": 1.4,
    },
    {
        "name": "Cocoa Dune Milk Classic 100g",
        "category": "Milk",
        "list_price_aed": 10.00,
        "unit_cost_aed": 4.50,
        "base_weekly_units": 600,
        "elasticity": -1.5,
        "display_lift": 1.20,
        "ramadan_lift": 1.5,
    },
    {
        "name": "Cocoa Dune Hazelnut 100g",
        "category": "Milk+Nut",
        "list_price_aed": 11.00,
        "unit_cost_aed": 5.20,
        "base_weekly_units": 500,
        "elasticity": -1.7,
        "display_lift": 1.30,
        "ramadan_lift": 1.3,
    },
    {
        "name": "Cocoa Dune Date & Almond Box 250g",
        "category": "Gift Box",
        "list_price_aed": 35.00,
        "unit_cost_aed": 18.00,
        "base_weekly_units": 150,
        "elasticity": -2.2,
        "display_lift": 1.40,
        "ramadan_lift": 2.2,
    },
    {
        "name": "Cocoa Dune White Pistachio 100g",
        "category": "White",
        "list_price_aed": 13.00,
        "unit_cost_aed": 6.50,
        "base_weekly_units": 300,
        "elasticity": -1.6,
        "display_lift": 1.20,
        "ramadan_lift": 1.3,
    },
    {
        "name": "Cocoa Dune Mini Bites 150g",
        "category": "Bites",
        "list_price_aed": 9.00,
        "unit_cost_aed": 3.80,
        "base_weekly_units": 450,
        "elasticity": -1.4,
        "display_lift": 1.15,
        "ramadan_lift": 1.35,
    },
]

NOISE_SD = 0.12  # lognormal multiplicative noise on weekly units
DISCOUNT_CHOICES = [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50, 0.60]
P_NO_DISCOUNT = 0.55


def week_start(i):
    return FIRST_WEEK + timedelta(days=7 * i)


def is_ramadan_week(w_start):
    w_end = w_start + timedelta(days=6)
    return any(w_start <= r_end and w_end >= r_start for r_start, r_end in RAMADAN_RANGES)


def make_sales_rows(rng):
    rows = []
    for product_id, p in enumerate(PRODUCTS, start=1):
        for retailer_id, r in enumerate(RETAILERS, start=1):
            for week_i in range(N_WEEKS):
                w_start = week_start(week_i)
                ramadan = is_ramadan_week(w_start)

                if rng.random() < P_NO_DISCOUNT:
                    discount = 0.0
                else:
                    discount = float(rng.choice(DISCOUNT_CHOICES))

                if discount > 0:
                    display = 1 if rng.random() < 0.5 else 0
                else:
                    display = 1 if rng.random() < 0.05 else 0

                price_ratio = 1 - discount
                expected = p["base_weekly_units"] * r["size_mult"]
                expected *= price_ratio ** p["elasticity"]
                if display:
                    expected *= p["display_lift"]
                if ramadan:
                    expected *= p["ramadan_lift"]

                noise = rng.lognormal(mean=0.0, sigma=NOISE_SD)
                units = max(0, round(expected * noise))

                rows.append(
                    {
                        "product_id": product_id,
                        "retailer_id": retailer_id,
                        "week_start_date": w_start.isoformat(),
                        "list_price_aed": p["list_price_aed"],
                        "unit_cost_aed": p["unit_cost_aed"],
                        "discount_depth": discount,
                        "display_flag": display,
                        "units_sold": units,
                        "is_ramadan": int(ramadan),
                    }
                )
    return rows


def build_db(rows):
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.execute(
        """CREATE TABLE products (
            product_id INTEGER PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            category TEXT NOT NULL,
            list_price_aed REAL NOT NULL,
            unit_cost_aed REAL NOT NULL
        )"""
    )
    cur.execute(
        """CREATE TABLE retailers (
            retailer_id INTEGER PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            channel TEXT NOT NULL,
            display_fee_aed REAL NOT NULL
        )"""
    )
    cur.execute(
        """CREATE TABLE sales (
            sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(product_id),
            retailer_id INTEGER NOT NULL REFERENCES retailers(retailer_id),
            week_start_date TEXT NOT NULL,
            list_price_aed REAL NOT NULL,
            unit_cost_aed REAL NOT NULL,
            discount_depth REAL NOT NULL,
            display_flag INTEGER NOT NULL,
            units_sold INTEGER NOT NULL,
            is_ramadan INTEGER NOT NULL
        )"""
    )

    for i, p in enumerate(PRODUCTS, start=1):
        cur.execute(
            "INSERT INTO products VALUES (?,?,?,?,?)",
            (i, p["name"], p["category"], p["list_price_aed"], p["unit_cost_aed"]),
        )
    for i, r in enumerate(RETAILERS, start=1):
        cur.execute(
            "INSERT INTO retailers VALUES (?,?,?,?)",
            (i, r["name"], r["channel"], r["display_fee_aed"]),
        )
    for row in rows:
        cur.execute(
            """INSERT INTO sales
            (product_id, retailer_id, week_start_date, list_price_aed,
             unit_cost_aed, discount_depth, display_flag, units_sold, is_ramadan)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                row["product_id"],
                row["retailer_id"],
                row["week_start_date"],
                row["list_price_aed"],
                row["unit_cost_aed"],
                row["discount_depth"],
                row["display_flag"],
                row["units_sold"],
                row["is_ramadan"],
            ),
        )

    con.commit()
    con.close()


def write_truth():
    truth = {
        "seed": SEED,
        "ramadan_ranges": [
            [r[0].isoformat(), r[1].isoformat()] for r in RAMADAN_RANGES
        ],
        "retailers": {
            r["name"]: {"size_mult": r["size_mult"], "display_fee_aed": r["display_fee_aed"]}
            for r in RETAILERS
        },
        "products": {
            p["name"]: {
                "elasticity": p["elasticity"],
                "display_lift": p["display_lift"],
                "ramadan_lift": p["ramadan_lift"],
                "base_weekly_units": p["base_weekly_units"],
                "noise_sd": NOISE_SD,
            }
            for p in PRODUCTS
        },
    }
    with open(TRUTH_PATH, "w") as f:
        json.dump(truth, f, indent=2)


def main():
    rng = np.random.default_rng(SEED)
    rows = make_sales_rows(rng)
    build_db(rows)
    write_truth()
    print(f"wrote {len(rows)} sales rows to {DB_PATH}")
    print(f"wrote truth to {TRUTH_PATH}")


if __name__ == "__main__":
    main()
