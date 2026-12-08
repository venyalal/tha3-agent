import pytest

from src.tools.simulator import simulate_promo, simulate_promo_distribution

PRODUCT = "Cocoa Dune Milk Classic 100g"
RETAILER = "Sahara Mart"


def test_distribution_has_p10_le_p50_le_p90():
    d = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0)
    assert d["p10_profit_aed"] <= d["p50_profit_aed"] <= d["p90_profit_aed"]


def test_prob_extra_profit_is_between_0_and_1():
    d = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0)
    assert 0.0 <= d["prob_extra_profit"] <= 1.0


def test_same_seed_is_reproducible():
    a = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0, seed=7)
    b = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0, seed=7)
    assert a == b


def test_impossibly_high_margin_floor_fails_the_plain_check():
    d = simulate_promo_distribution(PRODUCT, RETAILER, 0.50, 4, True, margin_floor_pct=99.0)
    assert d["meets_margin_floor"] is False


def test_low_margin_floor_passes_the_plain_check():
    d = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=10.0)
    assert d["meets_margin_floor"] is True


def test_meets_margin_floor_does_not_depend_on_the_elasticity_draws():
    # gross margin here is a function of price and unit cost alone, so
    # redrawing elasticity under a different seed must never flip it.
    a = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0, seed=1)
    b = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0, seed=99)
    assert a["meets_margin_floor"] == b["meets_margin_floor"]


def test_ramadan_scales_the_profit_distribution_by_the_fitted_lift():
    # With no display fee in the way, both baseline and promo units scale
    # by the same ramadan_lift, so every profit draw -- and therefore each
    # percentile -- scales by exactly that lift (whichever way the sign
    # points; this product's 20%/4-week promo actually loses money, and
    # Ramadan scales that loss up too).
    lift = simulate_promo(PRODUCT, RETAILER, 0.20, 4, False, ramadan=True)["ramadan_lift_used"]
    normal = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, False, margin_floor_pct=25.0, ramadan=False)
    ramadan = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, False, margin_floor_pct=25.0, ramadan=True)
    assert ramadan["p50_profit_aed"] == pytest.approx(normal["p50_profit_aed"] * lift, rel=1e-3)


def test_display_fee_can_outweigh_the_extra_display_units():
    # Sahara Mart charges 2,500 AED/week for a display; at this depth and
    # length the fee outweighs the extra profit the display lift brings
    # for Milk Classic, so adding a display actually lowers profit here.
    no_display = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, False, margin_floor_pct=25.0)
    with_display = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0)
    assert with_display["p50_profit_aed"] < no_display["p50_profit_aed"]
