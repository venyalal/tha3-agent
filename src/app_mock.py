"""The mock model used by the app. It reads products, retailers, budget
and dates out of the typed message with regular expressions and picks one
of the hand-written task lists in src.run. It does not reason."""

import re

from src.run import ScriptedBackend
from src.tools.database import query


def _names(table):
    return query(f"SELECT name FROM {table}")["name"].tolist()


def _short(product):
    """'Cocoa Dune Milk Classic 100g' -> 'milk classic'."""
    return re.sub(r"cocoa dune | \d+g$", "", product.lower())


def _number(pattern, text):
    found = re.search(pattern, text, re.IGNORECASE)
    return float(found.group(1).replace(",", "")) if found else None


def read_request(text):
    """Whatever constraints the text states; absent ones are left out."""
    lower = text.lower()
    date = re.search(r"\d{4}-\d{2}-\d{2}", text)
    found = {
        "products": [p for p in _names("products") if _short(p) in lower],
        "retailers": [r for r in _names("retailers") if r.lower() in lower],
        "budget_aed": _number(r"budget\D{0,15}?(\d[\d,]*)", text) or _number(r"(\d[\d,]*)\s*AED", text),
        "margin_floor_pct": _number(r"margin floor\D{0,15}?(\d+)", text),
        "start_date": date.group(0) if date else None,
    }
    return {key: value for key, value in found.items() if value}


class AppMock(ScriptedBackend):
    def __init__(self, message):
        lower = message.lower()
        goal = "check" if lower.startswith("check") else "history" if "past sales" in lower else "portfolio"
        super().__init__(goal)
        self.extraction = dict(read_request(message), goal=message)
        self.depth = (_number(r"(\d+)\s*% off", message) or 20) / 100
        self.weeks = int(_number(r"(\d+) weeks?", message) or 2)

    def generate(self, prompt, tag):
        reply = super().generate(prompt, tag)
        if tag == "analyst.choose" and reply["tool"] in ("simulator", "compare"):
            self._use_the_request(prompt, reply["arguments"]["promos"])
        return reply

    def _use_the_request(self, prompt, promos):
        """Put the typed depth and length in, and skip a dropped retailer."""
        gone = [r for r in _names("retailers") if f'"unavailable_retailers": ["{r}"' in prompt]
        usable = [r for r in self.extraction.get("retailers") or _names("retailers") if r not in gone]
        for number, promo in enumerate(promos):
            promo.update(discount_depth=round(self.depth + 0.1 * number, 2), weeks=self.weeks)
            if usable:
                promo["retailer"] = usable[0]
