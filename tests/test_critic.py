from src import critic, llm
from src.tools.simulator import simulate_promo

PRODUCT = "Cocoa Dune Milk Classic 100g"
RETAILER = "Sahara Mart"
RULES = {"max_discount_pct": {"value": 60.0}, "margin_floor_pct": {"value": 25.0}}


def _plan():
    promo = simulate_promo(PRODUCT, RETAILER, 0.20, 4, True)
    return {"promos": [dict(promo, start_date="2026-03-01")]}


def _review(plan, fits=True, budget=None):
    constraints = {
        "products": [PRODUCT], "retailers": [RETAILER], "margin_floor_pct": 25.0,
        "budget_aed": budget or plan["promos"][0]["promo_spend_aed"] + 1000,
    }
    model = llm.configure(llm.MockBackend({"critic.judge": [{"fits_goal": fits, "reason": "judged"}]}))
    return critic.review(plan, constraints, RULES, "goal", "message"), model.calls


def test_approves_a_clean_plan_that_fits_the_goal():
    verdict, calls = _review(_plan())
    assert verdict["approved"] and calls == 1


def test_model_can_reject_a_plan_that_passes_the_code_checks():
    verdict, _ = _review(_plan(), fits=False)
    assert not verdict["approved"] and not verdict["code_failed"]


def test_code_failure_cannot_be_approved_by_the_model():
    for change, word in [
        ({"incremental_profit_aed": 1e6}, "recomputed"),
        ({"discount_depth": 0.9}, "ceiling"),
        ({"retailer": "Qwikstop"}, "not available"),
    ]:
        plan = _plan()
        plan["promos"][0].update(change)
        verdict, calls = _review(plan)
        assert verdict["code_failed"] and not verdict["approved"] and calls == 0
        assert word in verdict["reason"]


def test_rejects_total_spend_over_budget():
    verdict, _ = _review(_plan(), budget=1)
    assert verdict["code_failed"] and "budget" in verdict["reason"]


def test_critic_judges_from_goal_rules_and_recomputed_numbers_only():
    prompts = []

    class Spy:
        def generate(self, prompt, tag):
            prompts.append(prompt)
            return {"fits_goal": True, "reason": "ok"}

    plan = _plan()
    plan["promos"][0]["analyst_reason"] = "SECRET REASONING"
    constraints = {"products": [PRODUCT], "retailers": [RETAILER], "margin_floor_pct": 25.0, "budget_aed": 1e6}
    llm.configure(Spy())
    verdict = critic.review(plan, constraints, RULES, "sell more in March", "message")
    assert verdict["approved"]
    for part in ("sell more in March", "max_discount_pct", "recomputed_promos", "incremental_profit_aed"):
        assert part in prompts[0]
    assert "SECRET REASONING" not in prompts[0]
