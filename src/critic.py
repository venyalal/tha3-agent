"""Critic: checks a proposed plan and records its verdict without ever
seeing the Analyst's reasoning, evidence summaries or messages.

First, plain code checks (the final authority on numbers and policy):
every promo is recomputed and tested against the retrieved rules and
the user's constraints. Only if all pass, one model call (tag
"critic.judge") judges whether the plan fits the user's stated goal.
That call sees the goal, the retrieved rules and the recomputed numbers.
That call can reject a plan; it can never approve one that failed a
code check, because it is not made at all in that case.
"""

import json

from src import analyst, llm
from src.schemas import CriticJudgement
from src.tools.simulator import simulate_promo

MAX_REJECTIONS = 3
TOLERANCE_AED = 0.5


def recompute(promo, rules):
    """The promo's numbers, worked out again from its inputs."""
    real = simulate_promo(
        promo["product"], promo["retailer"], promo["discount_depth"], promo["weeks"], promo["display"],
        max_discount=analyst.ceiling(rules),
    )
    return dict(real, start_date=promo.get("start_date"))


def code_check(plan, constraints, rules):
    """Return None if the plan passes, else the first reason it fails."""
    if not plan or not plan["promos"]:
        return "there is no promo in the plan"
    max_discount = analyst.ceiling(rules)
    floor = analyst.margin_floor(constraints, rules)
    seen, spend = set(), 0.0
    for p in plan["promos"]:
        name = f"{p['product']} at {p['retailer']}"
        if (p["product"], p["retailer"]) in seen:
            return f"{name} appears twice"
        seen.add((p["product"], p["retailer"]))
        if p["product"] not in constraints["products"]:
            return f"{name}: the user did not ask for this product"
        if p["retailer"] not in analyst.allowed_retailers(constraints):
            return f"{name}: this retailer is not available"
        if p["discount_depth"] > max_discount + 1e-9:
            return f"{name}: discount {p['discount_depth']:.0%} exceeds the policy ceiling of {max_discount:.0%}"
        real = recompute(p, rules)
        for key in ("incremental_profit_aed", "promo_spend_aed", "gross_margin_pct"):
            if abs(real[key] - p[key]) > TOLERANCE_AED:
                return f"{name}: recomputed {key}={real[key]} does not match the proposed {p[key]}"
        if real["gross_margin_pct"] < floor:
            return f"{name}: gross margin {real['gross_margin_pct']:.1f}% is below the floor of {floor:.0f}%"
        spend += real["promo_spend_aed"]
    if spend > constraints["budget_aed"] + TOLERANCE_AED:
        return f"total promo spend {spend:.2f} AED exceeds the budget of {constraints['budget_aed']} AED"
    return None


def judge_goal_fit(user_message, goal, constraints, rules, plan):
    context = {
        "user_message": user_message, "goal": goal, "constraints": constraints, "rules": rules,
        "recomputed_promos": [recompute(p, rules) for p in plan["promos"]],
    }
    prompt = (
        "You are the Critic. Judge only whether this plan fits what the user asked for. "
        "Numbers and policy have already been checked by code.\n"
        f"Reply with JSON matching {json.dumps(CriticJudgement.model_json_schema())}\n"
        f"CONTEXT: {json.dumps(context, default=str)}"
    )
    return llm.call(prompt, CriticJudgement, tag="critic.judge")


def review(plan, constraints, rules, goal, user_message):
    """Return {"approved", "code_failed", "reason"}."""
    problem = code_check(plan, constraints, rules)
    if problem:
        return {"approved": False, "code_failed": True, "reason": problem}
    try:
        judgement = judge_goal_fit(user_message, goal, constraints, rules, plan)
    except llm.LLMError as exc:
        return {"approved": False, "code_failed": False, "reason": f"goal-fit check unavailable: {exc}"}
    return {"approved": judgement.fits_goal, "code_failed": False, "reason": judgement.reason}
