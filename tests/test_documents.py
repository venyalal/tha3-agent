import os
from datetime import date

import pytest
from docx import Document
from icalendar import Calendar

from src.tools.documents import ApprovalRequired, write_docx, write_ics

PLAN = {
    "product": "Cocoa Dune Milk Classic 100g",
    "retailer": "Sahara Mart",
    "discount_depth": 0.2,
    "weeks": 4,
    "display": True,
    "start_date": date(2025, 3, 1),
    "result": {"baseline_units": 100.0, "promo_units": 150.0},
}


def test_ics_requires_approval(tmp_path):
    with pytest.raises(ApprovalRequired):
        write_ics(PLAN, str(tmp_path / "plan.ics"), approved=False)


def test_docx_requires_approval(tmp_path):
    with pytest.raises(ApprovalRequired):
        write_docx(PLAN, str(tmp_path / "plan.docx"), approved=False)


def test_ics_written_when_approved(tmp_path):
    out = write_ics(PLAN, str(tmp_path / "plan.ics"), approved=True)
    assert os.path.exists(out)
    with open(out, "rb") as f:
        cal = Calendar.from_ical(f.read())
    events = list(cal.walk("VEVENT"))
    assert len(events) == 1
    assert "Cocoa Dune Milk Classic 100g" in str(events[0].get("summary"))


def test_docx_written_when_approved(tmp_path):
    out = write_docx(PLAN, str(tmp_path / "plan.docx"), approved=True)
    assert os.path.exists(out)
    doc = Document(out)
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Cocoa Dune Milk Classic 100g" in text
    assert "Sahara Mart" in text
