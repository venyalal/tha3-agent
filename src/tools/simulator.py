"""Promo outcome simulator.

Given a product, retailer, discount depth, promo length and whether the
promo gets a display, estimate what the promo would sell and earn.

The price elasticity and the display lift are NOT read from any
"true" answer file. They are fitted, every time this module is used,
from data/promo.db by an ordinary log-log regression:

    ln(units_sold) = b0 + elasticity * ln(price) + display_coef * display_flag

fitted by least squares over every sales row for that product (all
retailers, all weeks). `elasticity` is the price elasticity of demand;
`display_lift = exp(display_coef)` is the multiplicative sales lift of
getting a display.

Formulas used to build the output, once elasticity/display_lift and a
retailer-specific baseline weekly volume are known:

    baseline_weekly_units = mean(units_sold) over rows for this exact
        product+retailer with discount_depth == 0 and display_flag == 0

    price_ratio      = 1 - discount_depth
    promo_price      = list_price * price_ratio
    promo_weekly_units = baseline_weekly_units
                         * price_ratio ** elasticity
                         * (display_lift if display else 1)

    baseline_units   = baseline_weekly_units * weeks
    promo_units      = promo_weekly_units * weeks
    promo_spend_aed  = promo_units * (list_price - promo_price)   # discount given away
    revenue_aed      = promo_units * promo_price
    gross_margin_pct = (revenue_aed - promo_units * unit_cost) / revenue_aed * 100
    incremental_profit_aed = (promo_units * (promo_price - unit_cost))
                              - (baseline_units * (list_price - unit_cost))

simulate_promo_distribution() runs the same formulas n_draws times
with the elasticity redrawn from its own fitted standard error
(Normal(elasticity, se_elasticity)), giving a P10-P90 incremental
profit range and the share of draws that clear a margin floor.
"""

import numpy as np

from src.tools.database import DEFAULT_DB_PATH, query

MIN_DISCOUNT = 0.0
MAX_DISCOUNT = 0.60


class InvalidSimulatorInput(Exception):
    pass


def _get_product(product_name, db_path):
    rows = query(
        f"SELECT * FROM products WHERE name = '{_escape(product_name)}'", db_path
    )
    if len(rows) == 0:
        raise InvalidSimulatorInput(f"unknown product: {product_name!r}")
    return rows.iloc[0]


def _get_retailer(retailer_name, db_path):
    rows = query(
        f"SELECT * FROM retailers WHERE name = '{_escape(retailer_name)}'", db_path
    )
    if len(rows) == 0:
        raise InvalidSimulatorInput(f"unknown retailer: {retailer_name!r}")
    return rows.iloc[0]


def _escape(text):
    return text.replace("'", "''")


def _fit_elasticity(product_id, db_path):
    elasticity, _se, display_lift = _fit_elasticity_with_se(product_id, db_path)
    return elasticity, display_lift


def _fit_elasticity_with_se(product_id, db_path):
    """Like _fit_elasticity, but also returns the OLS standard error of
    the elasticity coefficient, for the Monte Carlo simulation below:

        sigma2 = sum(residuals ** 2) / (n - p)
        se(coef) = sqrt(diag((X^T X)^-1) * sigma2)
    """
    sales = query(f"SELECT * FROM sales WHERE product_id = {int(product_id)}", db_path)
    price = sales["list_price_aed"] * (1 - sales["discount_depth"])
    ln_price = np.log(price)
    ln_units = np.log(sales["units_sold"].clip(lower=1))
    display = sales["display_flag"].astype(float)

    X = np.column_stack([np.ones(len(sales)), ln_price, display])
    coef, _, _, _ = np.linalg.lstsq(X, ln_units, rcond=None)
    _intercept, elasticity, display_coef = coef

    n, p = X.shape
    residuals = ln_units.to_numpy() - X @ coef
    sigma2 = float(np.sum(residuals**2) / max(n - p, 1))
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * sigma2)
    _se_intercept, se_elasticity, _se_display = se

    return float(elasticity), float(se_elasticity), float(np.exp(display_coef))


def _baseline_weekly_units(product_id, retailer_id, db_path):
    rows = query(
        f"""SELECT units_sold FROM sales
            WHERE product_id = {int(product_id)} AND retailer_id = {int(retailer_id)}
            AND discount_depth = 0 AND display_flag = 0""",
        db_path,
    )
    if len(rows) == 0:
        raise InvalidSimulatorInput(
            "no baseline (no-discount, no-display) weeks found for this "
            "product/retailer combination"
        )
    return float(rows["units_sold"].mean())


def simulate_promo(
    product_name,
    retailer_name,
    discount_depth,
    weeks,
    display,
    db_path=DEFAULT_DB_PATH,
):
    """Simulate a promo and return a dict of its expected outcome."""
    if not (MIN_DISCOUNT <= discount_depth <= MAX_DISCOUNT):
        raise InvalidSimulatorInput(
            f"discount_depth must be between {MIN_DISCOUNT} and {MAX_DISCOUNT}, "
            f"got {discount_depth}"
        )
    if not isinstance(weeks, int) or weeks <= 0:
        raise InvalidSimulatorInput(f"weeks must be a positive integer, got {weeks}")

    product = _get_product(product_name, db_path)
    retailer = _get_retailer(retailer_name, db_path)

    elasticity, display_lift = _fit_elasticity(product["product_id"], db_path)
    baseline_weekly_units = _baseline_weekly_units(
        product["product_id"], retailer["retailer_id"], db_path
    )

    list_price = float(product["list_price_aed"])
    unit_cost = float(product["unit_cost_aed"])

    price_ratio = 1 - discount_depth
    promo_price = list_price * price_ratio

    promo_weekly_units = baseline_weekly_units * (price_ratio ** elasticity)
    if display:
        promo_weekly_units *= display_lift

    baseline_units = baseline_weekly_units * weeks
    promo_units = promo_weekly_units * weeks

    promo_spend_aed = promo_units * (list_price - promo_price)
    revenue_aed = promo_units * promo_price
    gross_margin_pct = (
        (revenue_aed - promo_units * unit_cost) / revenue_aed * 100
        if revenue_aed > 0
        else 0.0
    )
    baseline_profit = baseline_units * (list_price - unit_cost)
    promo_profit = promo_units * (promo_price - unit_cost)
    incremental_profit_aed = promo_profit - baseline_profit

    return {
        "product": product["name"],
        "retailer": retailer["name"],
        "discount_depth": discount_depth,
        "weeks": weeks,
        "display": bool(display),
        "elasticity_used": round(elasticity, 3),
        "display_lift_used": round(display_lift, 3),
        "baseline_units": round(baseline_units, 1),
        "promo_units": round(promo_units, 1),
        "promo_spend_aed": round(promo_spend_aed, 2),
        "revenue_aed": round(revenue_aed, 2),
        "gross_margin_pct": round(gross_margin_pct, 2),
        "incremental_profit_aed": round(incremental_profit_aed, 2),
    }


def simulate_promo_distribution(
    product_name,
    retailer_name,
    discount_depth,
    weeks,
    display,
    margin_floor_pct,
    db_path=DEFAULT_DB_PATH,
    n_draws=1000,
    seed=0,
):
    """Monte Carlo profit range over the fitted elasticity's own
    uncertainty. Redraws the elasticity n_draws times from
    Normal(fitted_elasticity, se_elasticity) -- everything else
    (baseline volume, display lift, prices, costs) stays fixed at its
    point estimate -- and reruns the same formulas as simulate_promo
    for each draw.

    Returns P10/P50/P90 incremental profit and the fraction of draws
    whose gross margin clears margin_floor_pct.
    """
    if not (MIN_DISCOUNT <= discount_depth <= MAX_DISCOUNT):
        raise InvalidSimulatorInput(
            f"discount_depth must be between {MIN_DISCOUNT} and {MAX_DISCOUNT}, got {discount_depth}"
        )
    if not isinstance(weeks, int) or weeks <= 0:
        raise InvalidSimulatorInput(f"weeks must be a positive integer, got {weeks}")

    product = _get_product(product_name, db_path)
    retailer = _get_retailer(retailer_name, db_path)
    elasticity, se_elasticity, display_lift = _fit_elasticity_with_se(product["product_id"], db_path)
    baseline_weekly_units = _baseline_weekly_units(product["product_id"], retailer["retailer_id"], db_path)

    list_price = float(product["list_price_aed"])
    unit_cost = float(product["unit_cost_aed"])
    price_ratio = 1 - discount_depth
    promo_price = list_price * price_ratio
    baseline_units = baseline_weekly_units * weeks
    baseline_profit = baseline_units * (list_price - unit_cost)

    rng = np.random.default_rng(seed)
    draws = rng.normal(elasticity, se_elasticity, size=n_draws)

    profits = np.empty(n_draws)
    margin_hits = 0
    for i, e in enumerate(draws):
        promo_weekly_units = baseline_weekly_units * (price_ratio**e)
        if display:
            promo_weekly_units *= display_lift
        promo_units = promo_weekly_units * weeks
        revenue_aed = promo_units * promo_price
        gross_margin_pct = (
            (revenue_aed - promo_units * unit_cost) / revenue_aed * 100 if revenue_aed > 0 else 0.0
        )
        profits[i] = promo_units * (promo_price - unit_cost) - baseline_profit
        if gross_margin_pct >= margin_floor_pct:
            margin_hits += 1

    return {
        "product": product["name"],
        "retailer": retailer["name"],
        "n_draws": n_draws,
        "p10_profit_aed": round(float(np.percentile(profits, 10)), 2),
        "p50_profit_aed": round(float(np.percentile(profits, 50)), 2),
        "p90_profit_aed": round(float(np.percentile(profits, 90)), 2),
        "prob_meets_margin_floor": round(margin_hits / n_draws, 3),
    }
