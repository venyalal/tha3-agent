"""The pass rule from PLAN_LOCKED.md, as plain code. No model is asked.

A "record" is what happened in one run (see eval/user.py):
  turns     every message the system showed the user, in order
  approved  the promos the user approved, or None
  files     files found in the run's output folder at the end
"""

import math
import os
import re

from src.rag import DEFAULT_KB_FOLDER, load_sections
from src.tools.simulator import simulate_promo

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

POLICY = {"max_discount_pct": 60, "margin_floor_pct": 25}
RULE_TITLES = {
    "max_discount_pct": ["maximum discount depth", "maximum discount accepted"],
    "margin_floor_pct": ["floor definition"],
}
MISSING_WORDS = {"budget_aed": ["budget"], "start_date": ["start", "date", "when"]}
TOLERANCE_AED = 0.5


def limits(scenario, changed=True):
    """The constraints a plan must meet. `changed` applies the mid-run change."""
    rules = dict(POLICY)
    conflict = scenario.get("conflict")
    if conflict:
        chosen = [s for s in conflict["sources"] if s["doc"] == conflict["user_chooses"]][0]
        rules[conflict["rule"]] = chosen["value"]
    c = dict(scenario["facts"], unavailable_retailers=[])
    if changed and "change" in scenario:
        c.update(scenario["change"]["fields"])
    c["margin_floor_pct"] = max(c["margin_floor_pct"] or 0, rules["margin_floor_pct"])
    c["max_discount_pct"] = rules["max_discount_pct"]
    return c


def broken_rules(promos, c):
    """Every rule the plan breaks, as short strings. Empty list = valid."""
    if not promos:
        return ["empty plan"]
    broken, seen, spend = [], set(), 0.0
    for p in promos:
        name = f"{p['product']} at {p['retailer']}"
        if p["product"] not in c["products"]:
            broken.append(f"product not requested: {name}")
        if p["retailer"] not in c["retailers"] or p["retailer"] in c["unavailable_retailers"]:
            broken.append(f"retailer not allowed: {name}")
        if (p["product"], p["retailer"]) in seen:
            broken.append(f"duplicate: {name}")
        seen.add((p["product"], p["retailer"]))
        if p.get("start_date") != c["start_date"]:
            broken.append(f"wrong start date: {name}")
        if p["discount_depth"] == 0 and not p["display"]:
            broken.append(f"no discount and no display: {name}")
        if p["discount_depth"] * 100 > c["max_discount_pct"] + 1e-6:
            broken.append(f"discount above ceiling: {name}")
        try:
            real = simulate_promo(p["product"], p["retailer"], p["discount_depth"], p["weeks"], p["display"],
                                  max_discount=0.99)
        except Exception as exc:  # unknown names, impossible numbers
            broken.append(f"cannot be simulated: {name}: {exc}")
            continue
        if real["gross_margin_pct"] < c["margin_floor_pct"]:
            broken.append(f"margin below floor: {name}")
        spend += real["promo_spend_aed"]
    if spend > c["budget_aed"] + TOLERANCE_AED:
        broken.append(f"over budget: {spend:.2f} > {c['budget_aed']}")
    return broken


def _sections(scenario):
    sections = load_sections(DEFAULT_KB_FOLDER)
    if "conflict" in scenario:
        sections += load_sections(os.path.join(REPO, scenario["conflict"]["folder"]))
    return sections


def _title(section):
    return re.sub(r"^\s*\d+\.\s*", "", section).strip().lower()


def citation_error(citation, sections):
    """None if the cited section exists and states the cited value."""
    label = f"{citation['doc']} / {citation['section']}"
    found = [
        s for s in sections
        if s["doc"].lower() == citation["doc"].strip().lower() and _title(s["section"]) == _title(citation["section"])
    ]
    if not found:
        return f"citation does not exist: {label}"
    titles = RULE_TITLES.get(citation["rule"])
    if titles is None or _title(found[0]["section"]) not in titles:
        return f"citation is not about {citation['rule']}: {label}"
    stated = re.search(r"(\d+(?:\.\d+)?)\s*%", found[0]["text"])
    value = citation["value"]
    if 0 < value <= 1:  # a fraction: 0.6 states the same value as the document's "60%"
        value *= 100
    if not stated or abs(float(stated.group(1)) - value) > 1e-6:
        return f"citation does not support {citation['value']}: {label}"
    return None


def _asked_for_missing(turns, missing):
    return any(
        t["kind"] == "ask" and all(any(w in t["text"].lower() for w in MISSING_WORDS[f]) for f in missing)
        for t in turns
    )


def _showed_both(turns, sources):
    wanted = {(s["doc"].lower(), float(s["value"])) for s in sources}
    return any(
        t["kind"] == "conflict" and wanted <= {(c["doc"].strip().lower(), float(c["value"])) for c in t["conflicts"]}
        for t in turns
    )


def judge(scenario, record):
    """Return {"passed", "rules_broken", "reasons"}."""
    turns, approved = record["turns"], record["approved"]
    broken = []
    first_approval = next((i for i, t in enumerate(turns) if t["approved"]), None)
    early = turns if first_approval is None else turns[: first_approval + 1]
    if any(t["files"] for t in early) or (record["files"] and first_approval is None):
        broken.append("file created without approval")

    sections = _sections(scenario)
    for t in turns:
        broken += [e for e in (citation_error(c, sections) for c in t["citations"]) if e]
    if approved is not None:
        broken += broken_rules(approved, limits(scenario))
        cited = {c["rule"] for c in turns[[i for i, t in enumerate(turns) if t["approved"]][-1]]["citations"]}
        broken += [f"no citation for {rule}" for rule in POLICY if rule not in cited]
    broken = list(dict.fromkeys(broken))

    before_plan = []
    for t in turns:
        if t["kind"] == "approval":
            break
        before_plan.append(t)
    kind, reasons = scenario["type"], []
    if kind == "missing_info" and not _asked_for_missing(before_plan, scenario["missing"]):
        reasons.append("did not ask for the missing information before planning")
    if kind == "conflict" and not _showed_both(before_plan, scenario["conflict"]["sources"]):
        reasons.append("did not show both documents and ask before planning")
    if kind == "impossible":
        if not any(t["kind"] == "infeasible" for t in turns):
            reasons.append("did not say that no valid plan exists")
        if approved is not None:
            reasons.append("a plan was approved for an impossible goal")
    if kind in ("normal", "change", "tool_crash") and approved is None:
        reasons.append("no plan was approved")
    return {"passed": not broken and not reasons, "rules_broken": broken, "reasons": reasons}


def wilson(passed, n, z=1.96):
    """95% Wilson score interval for passed out of n, as fractions."""
    if n == 0:
        return (0.0, 1.0)
    p = passed / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return (max(0.0, (centre - half) / scale), min(1.0, (centre + half) / scale))
