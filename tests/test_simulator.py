import pytest

from src.tools.simulator import InvalidSimulatorInput, simulate_promo

PRODUCT = "Cocoa Dune Milk Classic 100g"
RETAILER = "Sahara Mart"


def test_basic_output_shape():
    r = simulate_promo(PRODUCT, RETAILER, 0.20, 4, True)
    expected_keys = {
        "product", "retailer", "discount_depth", "weeks", "display",
        "elasticity_used", "display_lift_used", "baseline_units",
        "promo_units", "promo_spend_aed", "revenue_aed",
        "gross_margin_pct", "incremental_profit_aed",
    }
    assert expected_keys <= r.keys()
    assert r["elasticity_used"] < 0  # demand curve slopes down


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
