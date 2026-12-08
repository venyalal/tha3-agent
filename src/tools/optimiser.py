"""Portfolio optimiser: choose several promos that share one budget.

For every (product, retailer) pair it scores a fixed grid of discount,
weeks and display with simulate_promo. A portfolio takes at most one
grid point per pair; the goal is the largest total incremental profit
with total spend <= budget. Each promo must have gross margin >=
margin_floor_pct and discount <= max_discount.

The search adds one pair at a time and keeps, for each spend bucket
(budget / 1000), only the most profitable portfolio so far. That is a
standard knapsack search; rounding into buckets means it can miss the
exact optimum by a very close alternative.

Only profit-making promos are combined. If none makes a profit, the
single best allowed promo is returned. If nothing is allowed at all, it
reports the binding constraint and the smallest relaxation (never one
that goes below the policy margin floor).
"""

import functools
import itertools

from src.tools.simulator import MAX_DISCOUNT, InvalidSimulatorInput, simulate_promo

WEEKS_GRID = [1, 2, 3, 4, 5, 6]
DISPLAY_GRID = [False, True]
POLICY_MARGIN_FLOOR = 25.0
BUCKETS = 1000


@functools.lru_cache(maxsize=None)
def _grid(product, retailer, max_discount):
    discounts = [round(x * 0.05, 2) for x in range(1, int(max_discount * 20 + 1e-9) + 1)]
    results = []
    for discount, weeks, display in itertools.product(discounts, WEEKS_GRID, DISPLAY_GRID):
        try:
            results.append(simulate_promo(product, retailer, discount, weeks, display, max_discount=max_discount))
        except InvalidSimulatorInput:
            continue
    return tuple(results)


def _best_portfolio(options_per_pair, budget_aed):
    best = {0: (0.0, 0.0, [])}  # spend bucket -> (profit, spend, promos)
    for options in options_per_pair:
        for profit, spend, promos in list(best.values()):
            for r in options:
                total = spend + r["promo_spend_aed"]
                if total > budget_aed:
                    continue
                key = int(total / budget_aed * BUCKETS)
                gain = profit + r["incremental_profit_aed"]
                if key not in best or gain > best[key][0]:
                    best[key] = (gain, total, promos + [r])
    return max(best.values(), key=lambda b: b[0])[2]


def optimise(products, retailers, budget_aed, margin_floor_pct, max_discount=MAX_DISCOUNT):
    """Return {"feasible": True, "promos", "total_spend_aed",
    "total_incremental_profit_aed"} or {"feasible": False, ...}."""
    grids = [_grid(p, r, max_discount) for p in products for r in retailers]
    allowed = [
        [r for r in g if r["gross_margin_pct"] >= margin_floor_pct and r["promo_spend_aed"] <= budget_aed]
        for g in grids
    ]
    singles = [r for options in allowed for r in options]
    if not singles:
        results = [r for g in grids for r in g]
        return {"feasible": False, **_infeasibility_report(results, budget_aed, margin_floor_pct, max_discount)}

    profitable = [[r for r in options if r["incremental_profit_aed"] > 0] for options in allowed]
    promos = _best_portfolio(profitable, budget_aed) or [max(singles, key=lambda r: r["incremental_profit_aed"])]
    promos = [dict(p) for p in promos]
    return {
        "feasible": True,
        "promos": promos,
        "total_spend_aed": round(sum(p["promo_spend_aed"] for p in promos), 2),
        "total_incremental_profit_aed": round(sum(p["incremental_profit_aed"] for p in promos), 2),
    }


def _infeasibility_report(results, budget_aed, margin_floor_pct, max_discount):
    budget_needed = min(
        (r["promo_spend_aed"] for r in results if r["gross_margin_pct"] >= margin_floor_pct),
        default=None,
    )
    margin_needed = max(
        (r["gross_margin_pct"] for r in results if r["promo_spend_aed"] <= budget_aed),
        default=None,
    )

    options = []
    if budget_needed is not None:
        options.append(("budget_aed", budget_needed - budget_aed, budget_needed))
    if margin_needed is not None and margin_needed >= POLICY_MARGIN_FLOOR:
        options.append(("margin_floor_pct", margin_floor_pct - margin_needed, margin_needed))

    if not options:
        return {
            "binding_constraint": "policy",
            "reason": f"no promo clears the constraints within the {max_discount:.0%} discount ceiling",
            "smallest_relaxation": None,
        }

    field, _, new_value = min(options, key=lambda o: abs(o[1]))
    return {
        "binding_constraint": field,
        "reason": f"relaxing {field} to {new_value} would make at least one promo possible",
        "smallest_relaxation": {"field": field, "new_value": new_value},
    }
