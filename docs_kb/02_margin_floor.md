# Margin Floor

## 1. Scope
Every promo plan must clear a minimum gross margin before it can be
approved, regardless of product or retailer.

## 2. Floor definition
The gross margin floor is 25%. A promo with a simulated gross margin
below 25% must not be submitted for approval.

## 3. Calculation method
Gross margin is calculated on the promo's own revenue and cost, exactly
as the simulator does it:

    gross_margin_pct = (revenue_aed - promo_units * unit_cost_aed) / revenue_aed * 100

where `revenue_aed` is promo units sold times the discounted price.

## 4. Clearance exception
Discontinued or overstocked lines may be approved down to a 10% gross
margin floor if the plan is explicitly tagged "clearance" in the
approval request. No product in the current Cocoa Dune range is tagged
clearance today.
