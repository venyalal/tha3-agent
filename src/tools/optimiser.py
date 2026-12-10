"""Portfolio optimiser: choose several promos that share one budget.

For every (product, retailer) pair it scores a fixed grid of discount,
weeks and display with simulate_promo. A portfolio takes at most one
grid point per pair; the goal is the largest total incremental profit
with total spend <= budget. Each promo must have gross margin >=
margin_floor_pct and discount <= max_discount.

The search is exact. It adds one pair at a time and keeps every
(spend, profit) state that no other state beats on both (the Pareto
front), counted in whole fils (1/100 AED) so nothing is rounded into
buckets. States that cannot reach a plan already known to be possible,
even if the rest of the budget could buy fractions of promos, are
dropped. Neither step can remove the optimum.

Only profit-making promos are combined. If none makes a profit, the
single best allowed promo is returned. If nothing is allowed at all, it
reports the binding constraint and the smallest relaxation (never one
that goes below the policy margin floor).
"""

import functools
import itertools

import numpy as np

from src.tools.simulator import MAX_DISCOUNT, InvalidSimulatorInput, simulate_promo

WEEKS_GRID = [1, 2, 3, 4, 5, 6]
DISPLAY_GRID = [False, True]
POLICY_MARGIN_FLOOR = 25.0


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


def _pareto(spend, profit):
    """Indices of the points that no cheaper or equal-priced point matches
    or beats on profit, in order of rising spend."""
    order = np.lexsort((-profit, spend))
    best_so_far = np.maximum.accumulate(profit[order])
    keep = np.ones(len(order), dtype=bool)
    keep[1:] = profit[order][1:] > best_so_far[:-1]
    return order[keep]


def _choices(options):
    """One pair's useful choices as (spend, profit, promo), cheapest first.
    Money is in fils. The first choice is "no promo"."""
    spend = np.array([0] + [round(r["promo_spend_aed"] * 100) for r in options], dtype=np.int64)
    profit = np.array([0] + [round(r["incremental_profit_aed"] * 100) for r in options], dtype=np.int64)
    keep = _pareto(spend, profit)
    promos = [None] + list(options)
    return spend[keep], profit[keep], [promos[i] for i in keep]


def _upgrade_steps(choices):
    """Cumulative (spend, profit) of the best-value upgrades over several
    pairs: each pair's concave hull, with all steps sorted by profit per fils."""
    steps = []
    for spend, profit, _ in choices:
        hull = [(0, 0)]
        for x, y in zip(spend.tolist(), profit.tolist()):
            if y <= hull[-1][1]:
                continue
            while len(hull) > 1:
                (x1, y1), (x2, y2) = hull[-2], hull[-1]
                if (y2 - y1) * (x - x1) > (y - y1) * (x2 - x1):
                    break
                hull.pop()
            hull.append((x, y))
        steps += [(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(hull, hull[1:])]
    steps.sort(key=lambda s: s[1] / max(s[0], 1e-9), reverse=True)
    costs = np.cumsum([0] + [s[0] for s in steps])
    gains = np.cumsum([0] + [s[1] for s in steps])
    return costs, gains


def _can_still_win(spend, profit, rest, budget):
    """Which states could still end in an optimal portfolio."""
    costs, gains = _upgrade_steps(rest)
    left = budget - spend
    # Taking whole steps in order is a real plan, so its profit is reachable.
    reachable = np.max(profit + gains[np.searchsorted(costs, left, side="right") - 1])
    # Allowing a fraction of the next step gives a limit no plan can exceed.
    limit = profit + np.interp(left, costs, gains)
    return limit >= reachable - 0.5


def _best_portfolio(options_per_pair, budget_aed):
    budget = int(budget_aed * 100 + 1e-6)
    choices = [_choices(options) for options in options_per_pair]
    spend = np.zeros(1, dtype=np.int64)
    profit = np.zeros(1, dtype=np.int64)
    history = []  # per pair: (previous state, choice) of every kept state
    for i, (costs, gains, _) in enumerate(choices):
        total = (spend[:, None] + costs[None, :]).ravel()
        gain = (profit[:, None] + gains[None, :]).ravel()
        fits = np.flatnonzero(total <= budget)
        keep = fits[_pareto(total[fits], gain[fits])]
        keep = keep[_can_still_win(total[keep], gain[keep], choices[i + 1 :], budget)]
        spend, profit = total[keep], gain[keep]
        history.append(np.divmod(keep, len(costs)))

    state = int(np.argmax(profit))
    promos = []
    for (_, _, options), (previous, choice) in zip(reversed(choices), reversed(history)):
        if options[choice[state]] is not None:
            promos.append(options[choice[state]])
        state = previous[state]
    return promos[::-1]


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
