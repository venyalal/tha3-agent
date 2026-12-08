"""Write a promo calendar (.ics) and a promo plan document (.docx).

Both functions require an approved plan: {"promos": [...]} or a single
promo dict. A promo has product, retailer, discount_depth, weeks,
display, start_date (a datetime.date) and the simulator's numbers
(either in the same dict or under "result"). Neither function will write
a file unless `approved=True` is passed -- otherwise they raise
ApprovalRequired, per the project's human-approval-before-finalising
rule.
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
    """One calendar event per promo."""
    _require_approval(approved)

    cal = Calendar()
    cal.add("prodid", "-//Cocoa Dune Promo Planner//EN")
    cal.add("version", "2.0")

    for promo in plan.get("promos", [plan]):
        event = Event()
        event.add(
            "summary",
            f"Promo: {promo['product']} @ {promo['retailer']} "
            f"({promo['discount_depth']:.0%} off)",
        )
        event.add("dtstart", promo["start_date"])
        event.add("dtend", promo["start_date"] + timedelta(weeks=promo["weeks"]))
        event.add("dtstamp", datetime.now())
        event.add(
            "description",
            f"Display: {'yes' if promo['display'] else 'no'}. Weeks: {promo['weeks']}.",
        )
        cal.add_component(event)

    with open(out_path, "wb") as f:
        f.write(cal.to_ical())
    return out_path


def write_docx(plan, out_path, approved):
    _require_approval(approved)

    doc = Document()
    doc.add_heading("Promo Plan", level=1)
    for promo in plan.get("promos", [plan]):
        doc.add_heading(f"{promo['product']} at {promo['retailer']}", level=2)
        doc.add_paragraph(f"Product: {promo['product']}")
        doc.add_paragraph(f"Retailer: {promo['retailer']}")
        doc.add_paragraph(f"Discount depth: {promo['discount_depth']:.0%}")
        doc.add_paragraph(f"Weeks: {promo['weeks']}")
        doc.add_paragraph(f"Display: {'yes' if promo['display'] else 'no'}")
        doc.add_paragraph(f"Start date: {promo['start_date'].isoformat()}")
        result = promo.get("result", promo)
        for key in [
            "baseline_units", "promo_units", "promo_spend_aed",
            "revenue_aed", "gross_margin_pct", "incremental_profit_aed",
        ]:
            if key in result:
                doc.add_paragraph(f"{key}: {result[key]}")

    doc.save(out_path)
    return out_path
