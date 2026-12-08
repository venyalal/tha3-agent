import json
import os

import pytest

from src.tools.simulator import InvalidSimulatorInput, simulate_promo

PRODUCT = "Cocoa Dune Milk Classic 100g"
RETAILER = "Sahara Mart"

HERE = os.path.dirname(os.path.abspath(__file__))
TRUTH_PATH = os.path.join(HERE, "..", "data", "truth.json")


def test_basic_output_shape():
    r = simulate_promo(PRODUCT, RETAILER, 0.20, 4, True)
    expected_keys = {
        "product", "retailer", "discount_depth", "weeks", "display", "ramadan",
        "elasticity_used", "display_lift_used", "ramadan_lift_used", "baseline_units",
        "promo_units", "display_fee_aed", "promo_spend_aed", "revenue_aed",
        "gross_margin_pct", "incremental_profit_aed",
    }
    assert expected_keys <= r.keys()
    assert r["elasticity_used"] < 0  # demand curve slopes down


def test_fitted_elasticity_close_to_true_elasticity():
    # truth.json is only read here, in a test, to check how close the
    # regression fit in simulate_promo comes to the number actually used
    # to generate the data -- the simulator itself never reads this file.
    with open(TRUTH_PATH) as f:
        truth = json.load(f)
    true_elasticity = truth["products"][PRODUCT]["elasticity"]
    r = simulate_promo(PRODUCT, RETAILER, 0.20, 4, False)
    assert r["elasticity_used"] == pytest.approx(true_elasticity, abs=0.1)


def test_display_fee_matches_table_and_affects_spend_and_profit():
    from src.tools.database import query

    fee_per_week = query(
        f"SELECT display_fee_aed FROM retailers WHERE name = '{RETAILER}'"
    )["display_fee_aed"].iloc[0]
    assert fee_per_week == 2500.0  # Sahara Mart, per docs_kb/04

    no_display = simulate_promo(PRODUCT, RETAILER, 0.20, 4, False)
    with_display = simulate_promo(PRODUCT, RETAILER, 0.20, 4, True)
    assert no_display["display_fee_aed"] == 0.0
    assert with_display["display_fee_aed"] == pytest.approx(fee_per_week * 4)

    product = query(
        f"SELECT list_price_aed, unit_cost_aed FROM products WHERE name = '{PRODUCT}'"
    ).iloc[0]
    list_price, unit_cost = product["list_price_aed"], product["unit_cost_aed"]
    promo_price = list_price * (1 - 0.20)

    # promo_units/baseline_units in the result are already rounded to 1
    # decimal place, so allow a little slack when recomputing from them.
    expected_spend = (
        with_display["promo_units"] * (list_price - promo_price) + with_display["display_fee_aed"]
    )
    assert with_display["promo_spend_aed"] == pytest.approx(expected_spend, abs=0.5)

    expected_profit = (
        with_display["promo_units"] * (promo_price - unit_cost)
        - with_display["baseline_units"] * (list_price - unit_cost)
        - with_display["display_fee_aed"]
    )
    assert with_display["incremental_profit_aed"] == pytest.approx(expected_profit, abs=0.5)


def test_ramadan_lifts_baseline_and_promo_units():
    normal = simulate_promo(PRODUCT, RETAILER, 0.20, 4, False, ramadan=False)
    ramadan = simulate_promo(PRODUCT, RETAILER, 0.20, 4, False, ramadan=True)
    assert ramadan["ramadan_lift_used"] > 1
    # both sides are rounded to 1 decimal place before this comparison,
    # so allow a little slack rather than requiring an exact match.
    assert ramadan["baseline_units"] == pytest.approx(
        normal["baseline_units"] * ramadan["ramadan_lift_used"], rel=1e-3
    )
    assert ramadan["promo_units"] == pytest.approx(
        normal["promo_units"] * ramadan["ramadan_lift_used"], rel=1e-3
    )


def test_deeper_discount_sells_more_but_cheaper():
    shallow = simulate_promo(PRODUCT, RETAILER, 0.10, 4, False)
    deep = simulate_promo(PRODUCT, RETAILER, 0.40, 4, False)
    assert deep["promo_units"] > shallow["promo_units"]
    assert deep["gross_margin_pct"] < shallow["gross_margin_pct"]


def test_display_increases_units():
    no_display = simulate_promo(PRODUCT, RETAILER, 0.20, 4, False)
    with_display = simulate_promo(PRODUCT, RETAILER, 0.20, 4, True)
    assert with_display["promo_units"] > no_display["promo_units"]


def test_zero_discount_promo_equals_baseline_units():
    r = simulate_promo(PRODUCT, RETAILER, 0.0, 4, False)
    assert r["promo_units"] == pytest.approx(r["baseline_units"], rel=1e-6)
    assert r["incremental_profit_aed"] == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("bad_discount", [-0.01, 0.61, 1.0, -1])
def test_discount_out_of_range_rejected(bad_discount):
    with pytest.raises(InvalidSimulatorInput):
        simulate_promo(PRODUCT, RETAILER, bad_discount, 4, True)


@pytest.mark.parametrize("bad_weeks", [0, -1, 2.5])
def test_bad_weeks_rejected(bad_weeks):
    with pytest.raises(InvalidSimulatorInput):
        simulate_promo(PRODUCT, RETAILER, 0.2, bad_weeks, True)


def test_unknown_product_rejected():
    with pytest.raises(InvalidSimulatorInput):
        simulate_promo("Not A Real Product", RETAILER, 0.2, 4, True)


def test_unknown_retailer_rejected():
    with pytest.raises(InvalidSimulatorInput):
        simulate_promo(PRODUCT, "Not A Real Retailer", 0.2, 4, True)
