"""Critic: independent, code-only review of a proposed plan.

"Independent of the Analyst's reasoning" means exactly that: review()
only ever looks at the proposed plan's raw numbers and arguments, plus
freshly retrieved rule text and a freshly recomputed simulation -- it
never reads the Analyst's `summary`/`reason` string, and there is no
LLM call anywhere in this file. A recompute-and-compare check cannot
be swayed by persuasive wording, which is the point of a critic.

review() returns a verdict dict: {"approved": bool, "reason": str,
"citations": [...]}. Rejections are counted by the caller (src.graph);
after MAX_REJECTIONS it must escalate to the user instead of calling
review() again.
"""

import re

from src.rag import NOT_FOUND, build_index

MAX_REJECTIONS = 3
TOLERANCE_AED = 0.5

_rag_index = None


def _get_rag_index():
    global _rag_index
    if _rag_index is None:
        _rag_index = build_index()
    return _rag_index


def _first_percent(text):
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    return float(m.group(1)) if m else None


def _retrieved_rule(question):
    hits = _get_rag_index().search(question)
    if hits == NOT_FOUND:
        return None, []
    citations = [{"doc": h["doc"], "section": h["section"]} for h in hits]
    for h in hits:
        value = _first_percent(h["text"])
        if value is not None:
            return value, citations
    return None, citations


def review(proposed_plan, budget_aed):
    """proposed_plan: {"product", "retailer", "discount_depth", "weeks",
    "display", "result": <simulate_promo output>}.

    The discount ceiling is checked first, before recomputing: a
    discount above the simulator's own hard limit would make
    simulate_promo raise, so a plan claiming one must be rejected
    without ever calling it."""
    from src.tools.simulator import MAX_DISCOUNT, simulate_promo

    max_discount, discount_citations = _retrieved_rule("What is the maximum discount depth allowed?")
    ceiling_pct = max_discount if max_discount is not None else MAX_DISCOUNT * 100
    if proposed_plan["discount_depth"] * 100 > ceiling_pct:
        return {
            "approved": False,
            "reason": f"discount depth {proposed_plan['discount_depth']:.0%} exceeds the policy ceiling of {ceiling_pct:.0f}%",
            "citations": discount_citations,
        }

    recomputed = simulate_promo(
        proposed_plan["product"], proposed_plan["retailer"],
        proposed_plan["discount_depth"], proposed_plan["weeks"], proposed_plan["display"],
    )
    for key in ("incremental_profit_aed", "promo_spend_aed", "gross_margin_pct"):
        if abs(recomputed[key] - proposed_plan["result"][key]) > TOLERANCE_AED:
            return {
                "approved": False,
                "reason": f"recomputed {key}={recomputed[key]} does not match the proposed {proposed_plan['result'][key]}",
                "citations": [],
            }

    margin_floor, margin_citations = _retrieved_rule("What is the gross margin floor?")
    if margin_floor is not None and recomputed["gross_margin_pct"] < margin_floor:
        return {
            "approved": False,
            "reason": f"gross margin {recomputed['gross_margin_pct']:.1f}% is below the policy floor of {margin_floor:.0f}%",
            "citations": margin_citations,
        }

    if recomputed["promo_spend_aed"] > budget_aed:
        return {
            "approved": False,
            "reason": f"promo spend {recomputed['promo_spend_aed']} AED exceeds the budget of {budget_aed} AED",
            "citations": [],
        }

    return {
        "approved": True,
        "reason": "recomputed numbers match and all retrieved rules are satisfied",
        "citations": discount_citations + margin_citations,
    }
