"""Write a promo calendar (.ics) and a promo plan document (.docx).

Both functions require an approved plan. A plan is a dict with at
least: product, retailer, discount_depth, weeks, display, start_date
(a datetime.date), and the simulator result dict under "result" (see
src/tools/simulator.py). Neither function will write a file unless
`approved=True` is passed -- otherwise they raise ApprovalRequired,
per the project's human-approval-before-finalising rule.
"""

from datetime import datetime, timedelta

from docx import Document
from icalendar import Calendar, Event


class ApprovalRequired(Exception):
    pass


def _require_approval(approved):
    if not approved:
        raise ApprovalRequired("a plan must be approved before writing a file")


def write_ics(plan, out_path, approved):
    _require_approval(approved)

    end_date = plan["start_date"] + timedelta(weeks=plan["weeks"])

    cal = Calendar()
    cal.add("prodid", "-//Cocoa Dune Promo Planner//EN")
    cal.add("version", "2.0")

    event = Event()
    event.add(
        "summary",
        f"Promo: {plan['product']} @ {plan['retailer']} "
        f"({plan['discount_depth']:.0%} off)",
    )
    event.add("dtstart", plan["start_date"])
    event.add("dtend", end_date)
    event.add("dtstamp", datetime.now())
    event.add(
        "description",
        f"Display: {'yes' if plan['display'] else 'no'}. "
        f"Weeks: {plan['weeks']}.",
    )
    cal.add_component(event)

    with open(out_path, "wb") as f:
        f.write(cal.to_ical())
    return out_path


def write_docx(plan, out_path, approved):
    _require_approval(approved)

    doc = Document()
    doc.add_heading("Promo Plan", level=1)
    doc.add_paragraph(f"Product: {plan['product']}")
    doc.add_paragraph(f"Retailer: {plan['retailer']}")
    doc.add_paragraph(f"Discount depth: {plan['discount_depth']:.0%}")
    doc.add_paragraph(f"Weeks: {plan['weeks']}")
    doc.add_paragraph(f"Display: {'yes' if plan['display'] else 'no'}")
    doc.add_paragraph(f"Start date: {plan['start_date'].isoformat()}")

    result = plan.get("result")
    if result:
        doc.add_heading("Simulated Outcome", level=2)
        for key in [
            "baseline_units", "promo_units", "promo_spend_aed",
            "revenue_aed", "gross_margin_pct", "incremental_profit_aed",
        ]:
            if key in result:
                doc.add_paragraph(f"{key}: {result[key]}")

    doc.save(out_path)
    return out_path
