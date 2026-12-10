from src.tools.optimiser import optimise

PRODUCT = "Cocoa Dune Milk Classic 100g"
RETAILERS = ["Sahara Mart", "Oasis Grocer"]

r = optimise(products=[PRODUCT], retailers=RETAILERS, budget_aed=4000, margin_floor_pct=10.0)
print(r["feasible"], r["best"]["discount_depth"], r["best"]["gross_margin_pct"], r["best"]["promo_spend_aed"], r["best"]["incremental_profit_aed"])
