from src import critic
from src.tools.simulator import simulate_promo

PRODUCT = "Cocoa Dune Milk Classic 100g"
RETAILER = "Sahara Mart"


def _plan(discount_depth=0.20, weeks=4, display=True, result=None):
    result = result or simulate_promo(PRODUCT, RETAILER, discount_depth, weeks, display)
    return {
        "product": PRODUCT, "retailer": RETAILER,
        "discount_depth": discount_depth, "weeks": weeks, "display": display,
        "result": result,
    }


def test_approves_a_clean_plan_within_budget():
    plan = _plan()
    verdict = critic.review(plan, budget_aed=plan["result"]["promo_spend_aed"] + 1000)
    assert verdict["approved"] is True
    assert verdict["citations"]


def test_rejects_when_numbers_do_not_recompute():
    plan = _plan()
    plan["result"] = dict(plan["result"])
    plan["result"]["incremental_profit_aed"] += 10_000  # tampered
    verdict = critic.review(plan, budget_aed=plan["result"]["promo_spend_aed"] + 1000)
    assert verdict["approved"] is False
    assert "recompute" in verdict["reason"]


def test_rejects_discount_over_policy_ceiling():
    # simulate_promo itself caps at 60%, so build a plan dict that claims
    # a discount above the ceiling without actually running it that way.
    plan = _plan(discount_depth=0.55)
    plan["discount_depth"] = 0.90  # claim an out-of-policy discount
    verdict = critic.review(plan, budget_aed=plan["result"]["promo_spend_aed"] + 1000)
    assert verdict["approved"] is False
    assert "ceiling" in verdict["reason"]


def test_rejects_spend_over_budget():
    plan = _plan()
    verdict = critic.review(plan, budget_aed=1)
    assert verdict["approved"] is False
    assert "budget" in verdict["reason"]


def test_ignores_analyst_reasoning_field():
    # review() is never even given a "reasoning"/"summary" field to read;
    # passing extra junk in the plan dict must not change the verdict.
    plan = _plan()
    plan["reasoning"] = "trust me, this is a great promo"
    verdict = critic.review(plan, budget_aed=plan["result"]["promo_spend_aed"] + 1000)
    assert verdict["approved"] is True
