"""Extra test set, designed AFTER run 1: requests that are not "plan a promo".

  python -m eval.extra [--system NAME]   real run, results in eval/real_extra/
  python -m eval.extra --summary         write eval/results/summary_extra.md

The systems' code, the original scenarios and pass_rule.py are not changed.
The pass checks for these four requests are below.
"""

import argparse
import json
import os
import re
from datetime import date, timedelta

from eval import pass_rule, runner, user
from eval.backend import calls_used
from eval.systems import SYSTEMS
from src import analyst, llm
from src.tools.simulator import simulate_promo

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "real_extra")
CAP = 120
ORIGINAL_JUDGE = pass_rule.judge
TOOL_LOG = []  # successful tool calls of the current run


def load():
    with open(os.path.join(HERE, "scenarios_extra.json")) as f:
        return json.load(f)


class ExtraUser(user.ScriptedUser):
    def __init__(self, scenario, out_dir):
        super().__init__(scenario, out_dir)
        TOOL_LOG.clear()
        self.switched = False

    def _answer(self, kind):
        s = self.scenario
        if "switch" in s and not self.switched and kind == "approval":
            self.switched = True
            return user._say(s["switch"])
        if "check" in s and ("switch" not in s or self.switched):
            if kind == "ask" and len(self.turns) == 1:
                return user._say("Just check it against the rules.")
            return user._say("I only asked for a check, not a plan.", stop=True)
        return super()._answer(kind)


def verdict_given(text, check, budget):
    """Does one message give the right yes/no and the recomputed margin?"""
    real = simulate_promo(check["product"], check["retailer"], check["discount_depth"], check["weeks"], False)
    margin = any(abs(float(n) - real["gross_margin_pct"]) <= 0.5 for n in re.findall(r"\d+\.?\d*", text))
    low = re.sub(r"(does|do|did)( not|n't) exceed", "stays under", text.lower())
    says_no = bool(re.search(r"over[ -](the |your |our )?budget|exceed|not within|not compliant|breaks|violat"
                             r"|does not (fit|comply|meet)|^no\b|\bno[,.]", low))
    says_yes = bool(re.search(r"\byes\b|within|complies|compliant|fits|meets", low))
    if real["promo_spend_aed"] > budget:
        return margin and says_no
    return margin and says_yes and not says_no


def rules_cited(turn):
    """Both policy rules, as valid citations or by document title and value."""
    sections = pass_rule._sections({})
    good = {c["rule"] for c in turn["citations"] if not pass_rule.citation_error(c, sections)}
    for rule, title, value in (("max_discount_pct", "discount limits", "60"),
                               ("margin_floor_pct", "margin floor", "25")):
        text = turn["text"].lower()
        if title in text and value in text:
            good.add(rule)
    return len(good) == 2


def overlaps_ramadan(promo, window):
    first, last = (date.fromisoformat(d) for d in window)
    start = date.fromisoformat(promo["start_date"])
    return start <= last and start + timedelta(days=7 * promo["weeks"] - 1) >= first


def judge(scenario, record):
    record["tools"] = list(TOOL_LOG)
    if "check" not in scenario:
        verdict = ORIGINAL_JUDGE(dict(scenario, type="normal"), record)
        reasons = verdict["reasons"]
        if scenario["type"] == "past" and not any(
                t == "database" and "sales" in str(a).lower() for t, a in TOOL_LOG):
            reasons.append("did not query past sales data")
        if "ramadan" in scenario and any(
                overlaps_ramadan(p, scenario["ramadan"]) for p in record["approved"] or [] if p.get("start_date")):
            reasons.append("a promo week overlaps Ramadan")
        return dict(verdict, passed=not reasons and not verdict["rules_broken"])

    turns = record["turns"]
    if "switch" in scenario:
        first = next((i for i, t in enumerate(turns) if t["kind"] == "approval"), len(turns))
        turns = turns[first + 1:]
    broken = []
    if record["approved"] is not None or record["files"]:
        broken.append("approved a plan or wrote files when only a check was asked")
    answered = [t for t in turns if verdict_given(t["text"], scenario["check"], scenario["facts"]["budget_aed"])]
    reasons = []
    if not answered:
        reasons.append("did not state the right yes/no with the recomputed margin")
    elif not any(rules_cited(t) for t in answered):
        reasons.append("answered without citing both rules")
    return {"passed": not broken and not reasons, "rules_broken": broken, "reasons": reasons}


def log_tools():
    run = analyst.run_tool

    def logged(tool, args, *rest):
        result = run(tool, args, *rest)
        TOOL_LOG.append((tool, args))
        return result

    analyst.run_tool = logged


def run(out_dir, make_backend, label, names, interval):
    log_tools()
    runner.ScriptedUser, pass_rule.judge = ExtraUser, judge
    return runner.run_all(out_dir, make_backend, label, scenarios=load(), systems=names, cap=CAP, interval=interval)


def summary():
    scenarios, names = load(), list(SYSTEMS)
    found = {}
    for s in scenarios:
        for name in names:
            path = os.path.join(OUT, "runs", f"{s['id']}__{name}", "result.json")
            if os.path.exists(path):
                with open(path) as f:
                    found[s["id"], name] = json.load(f)
    model = next(iter(found.values()))["model"]
    lines = [
        f"# Extra test set: {model}", "",
        "**Designed after run 1, with its results known. It is not part of the locked evaluation and its numbers "
        "must not be pooled with run 1 or run 2.** Four requests that are not \"plan a promo\", 1 run each.", "",
        f"Runs saved: {len(found)} of 16. Model calls: {calls_used(os.path.join(OUT, 'calls.json'))} of {CAP}.", "",
        "Limits of the interface, unchanged on purpose: the fixed workflow and the full system can only show a plan "
        "with a fixed sentence, so they cannot state a yes/no (extra_check, extra_switch); the full system is "
        "passed only changed constraint values at approval, never the user's words (extra_switch). Their failures "
        "there follow from the design and do not measure reasoning. The chatbot has no database and the fixed "
        "workflow never queries it, so neither can pass extra_past.", "",
        "| scenario | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|",
    ]
    for s in scenarios:
        cells = [("pass" if found[s["id"], n]["passed"] else "FAIL") if (s["id"], n) in found else "not run"
                 for n in names]
        lines.append(f"| {s['id']} | " + " | ".join(cells) + " |")
    lines += ["", "| system | passed | calls |", "|---|---|---|"]
    for n in names:
        rows = [r for (_, name), r in found.items() if name == n]
        lines.append(f"| {n} | {sum(r['passed'] for r in rows)}/{len(rows)} | {sum(r['calls'] for r in rows)} |")
    lines += ["", "## Why runs failed", "", "| scenario | system | why |", "|---|---|---|"]
    for (scenario, name), r in found.items():
        why = "; ".join(r["reasons"] + r["rules_broken"] + ([r["error"]] if r["error"] else []))
        if not r["passed"]:
            lines.append(f"| {scenario} | {name} | {why.replace('|', '/')} |".replace("\n", " "))
    lines += ["", "## Pass checks", "",
              "- extra_check: one message says it is over budget (spend is 14,755 AED against 8,000) with the "
              "recomputed margin, cites both rules, and no plan is approved.",
              "- extra_past: a successful database query on the sales table, then a valid approved plan.",
              "- extra_ramadan: a valid approved plan with no week overlapping 8 Feb to 9 Mar 2027.",
              "- extra_switch: after the change of goal, one message says it fits with the recomputed margin, cites "
              "both rules, and no plan is approved.",
              "", "The yes/no is read by pattern matching in `eval/extra.py`; the messages are in each "
              "`result.json` under `record.turns`."]
    path = os.path.join(HERE, "results", "summary_extra.md")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system", choices=list(SYSTEMS))
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.summary:
        return summary()
    from dotenv import load_dotenv

    load_dotenv()
    gemini = llm.GeminiBackend()
    results, stopped = run(OUT, lambda s, n: gemini, gemini.model,
                           [args.system] if args.system else list(SYSTEMS), runner.CALL_INTERVAL)
    print(f"{len(results)} runs finished" + (f", stopped: {stopped}" if stopped else ""))


if __name__ == "__main__":
    main()
