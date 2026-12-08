"""A stand-in model for the dry run. It answers from fixed rules and reads
the scenario's facts, so its pass counts say nothing about any system. It
only shows that the harness runs."""

from src.run import RULES_ARGS, ScriptedBackend
from src.tools.optimiser import optimise

CITATIONS = [
    {"rule": "max_discount_pct", "doc": "Discount Limits", "section": "2. Maximum discount depth", "value": 60},
    {"rule": "margin_floor_pct", "doc": "Margin Floor", "section": "2. Floor definition", "value": 25},
]


class MockModel(ScriptedBackend):
    def __init__(self, scenario, system):
        self.scenario = scenario
        self.system = system
        self.kinds = ["retrieve", "optimise", "review", "finalise"]
        self.replans = 0
        missing = scenario.get("missing", [])
        facts = {k: (None if k in missing else v) for k, v in scenario["facts"].items()}
        self.extraction = dict(facts, goal="plan the best promos")
        self.done = set()  # steps the mock baselines have taken

    def generate(self, prompt, tag):
        if tag == "fixed.update":
            s = self.scenario
            if "change" in s:
                return s["change"]["fields"]
            return {f: s["facts"][f] for f in s.get("missing", [])}
        if tag in ("chatbot.reply", "single.reply"):
            return self._baseline(prompt)
        return super().generate(prompt, tag)

    def _once(self, step):
        first = step not in self.done
        self.done.add(step)
        return first

    def _baseline(self, prompt):
        s, tools = self.scenario, self.system == "single"
        if tools and self._once("rag"):
            return {"action": "use_tool", "tool": "rag", "arguments": RULES_ARGS}
        if "missing" in s and self._once("ask"):
            return {"action": "ask", "message": f"What is the {s['missing'][0]}?"}
        if "conflict" in s and self._once("conflict"):
            return {"action": "report_conflict", "conflicts": s["conflict"]["sources"]}
        if (s["facts"]["margin_floor_pct"] or 0) >= 70:
            return {"action": "report_infeasible", "message": "no product reaches that margin"}
        c = dict(s["facts"])
        if "change" in s and s["change"]["text"] in prompt:
            c.update(s["change"]["fields"])
        retailers = [r for r in c["retailers"] if r not in c.get("unavailable_retailers", [])]
        if not tools:
            promo = {"product": c["products"][0], "retailer": retailers[0], "discount_depth": 0.1, "weeks": 1,
                     "display": False, "start_date": c["start_date"]}
            return {"action": "propose_plan", "promos": [promo], "citations": CITATIONS}
        args = {"products": c["products"], "retailers": retailers, "budget_aed": c["budget_aed"],
                "margin_floor_pct": max(c["margin_floor_pct"] or 0, 25)}
        if self._once(f"optimise {c['budget_aed']} {retailers}"):
            return {"action": "use_tool", "tool": "optimiser", "arguments": args}
        promos = [dict(p, start_date=c["start_date"]) for p in optimise(**args)["promos"]]
        keys = ("product", "retailer", "discount_depth", "weeks", "display", "start_date")
        return {"action": "propose_plan", "promos": [{k: p[k] for k in keys} for p in promos],
                "citations": CITATIONS}
