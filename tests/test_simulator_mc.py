from src.tools.simulator import simulate_promo_distribution

PRODUCT = "Cocoa Dune Milk Classic 100g"
RETAILER = "Sahara Mart"


def test_distribution_has_p10_le_p50_le_p90():
    d = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0)
    assert d["p10_profit_aed"] <= d["p50_profit_aed"] <= d["p90_profit_aed"]


def test_probability_is_between_0_and_1():
    d = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0)
    assert 0.0 <= d["prob_meets_margin_floor"] <= 1.0


def test_same_seed_is_reproducible():
    a = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0, seed=7)
    b = simulate_promo_distribution(PRODUCT, RETAILER, 0.20, 4, True, margin_floor_pct=25.0, seed=7)
    assert a == b


def test_impossibly_high_margin_floor_gives_low_probability():
    d = simulate_promo_distribution(PRODUCT, RETAILER, 0.50, 4, True, margin_floor_pct=99.0)
    assert d["prob_meets_margin_floor"] < 0.1
