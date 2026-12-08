from src.tools.optimiser import optimise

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
