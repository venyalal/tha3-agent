"""Grid-search optimiser over discount depth, promo length and display.

For every (product, retailer, discount, weeks, display) point on a
small fixed grid, it scores the point with
`src.tools.simulator.simulate_promo` and keeps the feasible point with
the highest incremental profit. This is not a continuous optimiser --
with 6 products, 3 retailers, 12 discount steps, 6 week lengths and 2
display settings there are at most 2,592 points, cheap enough to score
every one of them and easy to explain in a viva.

Feasible means: promo_spend_aed <= budget_aed, gross_margin_pct >=
margin_floor_pct, and discount_depth <= max_discount (the hard policy
ceiling, never relaxed).

If nothing is feasible, `optimise()` reports which of the two
negotiable constraints (budget, margin floor) is closer to being
satisfiable, and the smallest change to it that would make at least
one grid point feasible.
"""

import itertools

from src.tools.simulator import InvalidSimulatorInput, simulate_promo

DISCOUNT_GRID = [round(x * 0.05, 2) for x in range(1, 13)]  # 5% .. 60%
WEEKS_GRID = [1, 2, 3, 4, 5, 6]
DISPLAY_GRID = [False, True]


def _all_results(products, retailers):
    for product, retailer, discount, weeks, display in itertools.product(
        products, retailers, DISCOUNT_GRID, WEEKS_GRID, DISPLAY_GRID
    ):
        try:
            yield simulate_promo(product, retailer, discount, weeks, display)
        except InvalidSimulatorInput:
            continue


def _is_feasible(result, budget_aed, margin_floor_pct, max_discount):
    return (
        result["promo_spend_aed"] <= budget_aed
        and result["gross_margin_pct"] >= margin_floor_pct
        and result["discount_depth"] <= max_discount
    )


def optimise(products, retailers, budget_aed, margin_floor_pct, max_discount=0.60):
    """Return {"feasible": True, "best": <simulate_promo result>} or
    {"feasible": False, "binding_constraint": ..., "smallest_relaxation": ...}."""
    results = list(_all_results(products, retailers))
    feasible = [r for r in results if _is_feasible(r, budget_aed, margin_floor_pct, max_discount)]

    if feasible:
        best = max(feasible, key=lambda r: r["incremental_profit_aed"])
        return {"feasible": True, "best": best}

    return {"feasible": False, **_infeasibility_report(results, budget_aed, margin_floor_pct, max_discount)}


def _infeasibility_report(results, budget_aed, margin_floor_pct, max_discount):
    under_discount = [r for r in results if r["discount_depth"] <= max_discount]

    budget_needed = min(
        (r["promo_spend_aed"] for r in under_discount if r["gross_margin_pct"] >= margin_floor_pct),
        default=None,
    )
    margin_floor_needed = max(
        (r["gross_margin_pct"] for r in under_discount if r["promo_spend_aed"] <= budget_aed),
        default=None,
    )

    options = []
    if budget_needed is not None:
        options.append(("budget_aed", budget_needed - budget_aed, round(budget_needed, 2)))
    if margin_floor_needed is not None:
        options.append(("margin_floor_pct", margin_floor_needed - margin_floor_pct, round(margin_floor_needed, 2)))

    if not options:
        return {
            "binding_constraint": "discount_ceiling",
            "reason": f"no grid point clears both budget and margin floor even at the {max_discount:.0%} discount ceiling",
            "smallest_relaxation": None,
        }

    field, delta, new_value = min(options, key=lambda o: abs(o[1]))
    return {
        "binding_constraint": field,
        "reason": f"relaxing {field} to {new_value} would make at least one grid point feasible",
        "smallest_relaxation": {"field": field, "new_value": new_value},
    }
