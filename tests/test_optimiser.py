import itertools
import random

from src.tools.optimiser import _best_portfolio, optimise

PRODUCTS = ["Cocoa Dune Milk Classic 100g", "Cocoa Dune Dark 70% 100g"]
RETAILERS = ["Sahara Mart", "Oasis Grocer"]


def test_feasible_goal_returns_a_portfolio_within_one_budget():
    r = optimise(PRODUCTS, RETAILERS, budget_aed=5000, margin_floor_pct=25.0)
    assert r["feasible"] is True
    assert r["total_spend_aed"] <= 5000
    pairs = [(p["product"], p["retailer"]) for p in r["promos"]]
    assert len(pairs) == len(set(pairs))
    assert all(p["gross_margin_pct"] >= 25.0 and p["discount_depth"] <= 0.60 for p in r["promos"])


def test_infeasible_tiny_budget_reports_budget_as_binding():
    r = optimise(PRODUCTS, RETAILERS, budget_aed=1, margin_floor_pct=25.0)
    assert r["feasible"] is False
    assert r["binding_constraint"] == "budget_aed"
    assert r["smallest_relaxation"]["new_value"] > 1


def test_infeasible_margin_floor_reports_margin_as_binding():
    r = optimise(["Cocoa Dune Milk Classic 100g"], ["Sahara Mart"], budget_aed=5000, margin_floor_pct=99.0)
    assert r["feasible"] is False
    assert r["binding_constraint"] == "margin_floor_pct"
    assert r["smallest_relaxation"]["new_value"] < 99.0


def _brute_force(options_per_pair, budget):
    best = 0
    for combo in itertools.product(*[[None] + options for options in options_per_pair]):
        chosen = [r for r in combo if r is not None]
        if sum(round(r["promo_spend_aed"] * 100) for r in chosen) <= round(budget * 100):
            best = max(best, sum(round(r["incremental_profit_aed"] * 100) for r in chosen))
    return best


def test_search_matches_brute_force_on_random_cases():
    rng = random.Random(0)
    for _ in range(500):
        options_per_pair = [
            [
                {
                    "promo_spend_aed": rng.randint(1, 100_000) / 100,
                    "incremental_profit_aed": rng.randint(1, 50_000) / 100,
                }
                for _ in range(rng.randint(0, 6))
            ]
            for _ in range(rng.randint(1, 5))
        ]
        budget = rng.randint(1, 250_000) / 100
        chosen = _best_portfolio(options_per_pair, budget)
        assert sum(round(r["promo_spend_aed"] * 100) for r in chosen) <= round(budget * 100)
        assert sum(round(r["incremental_profit_aed"] * 100) for r in chosen) == _brute_force(options_per_pair, budget)
        for options in options_per_pair:
            assert sum(r in options for r in chosen) <= 1
