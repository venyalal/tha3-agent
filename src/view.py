"""Turns the agent state into things to show: the task graph, plain
sentences, the plan details and answers to follow-up questions."""

from datetime import date, timedelta

from src import analyst
from src.faults import CONFLICT_FOLDER
from src.graph import next_actionable_task
from src.rag import DEFAULT_KB_FOLDER, load_sections
from src.tools.simulator import simulate_promo_distribution

COLOURS = {"done": "#0F3D2E", "failed": "#4A1515", "next": "#4A3A10", "pending": "#1E1E24", "dropped": "#121216"}
AGENTS = {"planner": "Planner", "analyst": "Analyst", "critic": "Critic", "user": "You",
          "guardrail": "A code guardrail", "faults": "Break-it"}
VERBS = {"extract": "read the request", "add": "set the task list", "continue": "kept the task list",
         "drop": "dropped tasks", "reorder": "reordered tasks", "stop": "stopped the run",
         "approve": "approved the plan", "reject": "rejected the plan", "edit": "edited the plan",
         "need_info": "asked for more information", "invalid_plan": "could not make a valid task list"}


def task_graph(tasks):
    """The task list as a Graphviz DOT string, coloured by status."""
    upcoming = next_actionable_task(tasks)
    lines = ["digraph tasks {", 'bgcolor="transparent"; ranksep=0.35;',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, color="#3F3F46", fontcolor="#E8E8EC", penwidth=1.2, margin="0.25,0.08"];',
             'edge [color="#52525B", arrowsize=0.7];']
    for t in tasks:
        status = "next" if upcoming and t["id"] == upcoming["id"] else t["status"]
        label = f"{t['kind'].replace('_', ' ')}\\n{t['owner']}, {status}"
        lines.append(f'"{t["id"]}" [label="{label}", fillcolor="{COLOURS[status]}"];')
        lines += [f'"{d}" -> "{t["id"]}";' for d in t["depends_on"]]
    return "\n".join(lines + ["}"])


def sentence(entry):
    """One trace row as a sentence: who, which tool, why."""
    who = AGENTS.get(entry["agent"], entry["agent"])
    action, tool = entry["action"], entry["tool"]
    why = entry["reason"] or entry["result_summary"] or "no reason recorded"
    if action == "run_tool":
        return f"{who} used the {tool} tool. Reason: {why}"
    if action == "diagnose":
        where = f" in {tool}" if tool else ""
        return f"{who} diagnosed a failure{where}. {why}"
    if action == "substitute":
        return f"{who} switched to the {tool} tool."
    return f"{who} {VERBS.get(action, action.replace('_', ' '))}. {why}"


def diagnoses(trace):
    """The trace sentences that say what went wrong and what was done."""
    triggers = ("[budget cut", "[retailer dropped", "[tool fallback", "[conflict")

    def relevant(e):
        return (e["action"] in ("diagnose", "substitute", "stop", "refuse", "resolve_conflict")
                or e["agent"] == "faults" or (e["reason"] or "").startswith(triggers))

    return [sentence(e) for e in trace if relevant(e)]


def plan_details(plan, constraints, rules):
    """The facts shown for each promo. The profit range and the chance
    of extra profit come from the simulator's Monte Carlo draws."""
    floor = analyst.margin_floor(constraints, rules)
    details = []
    for p in plan["promos"]:
        spread = simulate_promo_distribution(
            p["product"], p["retailer"], p["discount_depth"], p["weeks"], p["display"], floor,
            max_discount=analyst.ceiling(rules),
        )
        start = date.fromisoformat(p["start_date"])
        end = start + timedelta(weeks=p["weeks"], days=-1)
        details.append({
            "Product": p["product"],
            "Retailer": p["retailer"],
            "Dates": f"{start} to {end}",
            "Discount": f"{p['discount_depth']:.0%}",
            "Display": "yes" if p["display"] else "no",
            "Spend (AED)": f"{p['promo_spend_aed']:,.0f}",
            "Extra profit, P10 to P90 (AED)": f"{spread['p10_profit_aed']:,.0f} to {spread['p90_profit_aed']:,.0f}",
            f"Margin floor {floor:.0f}% met": "yes" if spread["meets_margin_floor"] else "no",
            "Chance of extra profit": f"{spread['prob_extra_profit']:.0%}",
        })
    return details


def citations(state):
    """The sections behind the rules and searches, each with its text."""
    texts = {(s["doc"], s["section"]): s["text"]
             for folder in (DEFAULT_KB_FOLDER, CONFLICT_FOLDER) for s in load_sections(folder)}
    cited = [(r["doc"], r["section"]) for r in state.get("rules", {}).values()]
    cited += [(c["doc"], c["section"]) for e in state.get("evidence", []) for c in e["citations"]]
    return [{"doc": d, "section": s, "text": texts[(d, s)]} for d, s in dict.fromkeys(cited)]


def answer_question(question, state):
    """Follow-up questions are answered by code from the run, with no
    model call."""
    words = question.lower()
    rules = state.get("rules", {})
    if any(w in words for w in ("rule", "policy", "floor", "ceiling", "discount", "source")) and rules:
        return " ".join(
            f"{name.replace('_pct', '').replace('_', ' ').capitalize()}: {r['value']:g}% "
            f"[{r['doc']}, section {r['section']}]." for name, r in rules.items()
        )
    plan = state.get("proposed_plan")
    if any(w in words for w in ("spend", "profit", "cost", "budget")) and plan:
        return (f"The plan spends {plan['total_spend_aed']:,.0f} AED of a "
                f"{state['constraints']['budget_aed']:,.0f} AED budget and expects "
                f"{plan['total_incremental_profit_aed']:,.0f} AED of extra profit.")
    verdicts = [e for e in state.get("trace", []) if e["agent"] == "critic"]
    if any(w in words for w in ("why", "critic", "check")) and verdicts:
        return sentence(verdicts[-1])
    return ("I can answer questions about the policy rules, the spend and profit, and the Critic's verdict. "
            "To change the plan, state a new budget, retailer, start date or margin floor without a question mark.")


def compare(before, after):
    """Rows setting two plans side by side, one per product and retailer."""
    def by_pair(plan):
        return {(p["product"], p["retailer"]): p for p in (plan or {}).get("promos", [])}

    def text(p):
        if not p:
            return "not in plan"
        return f"{p['discount_depth']:.0%} off, {p['weeks']} weeks, spend {p['promo_spend_aed']:,.0f} AED"

    old, new = by_pair(before), by_pair(after)
    rows = [{"Item": f"{a} at {b}", "Before": text(old.get((a, b))), "After": text(new.get((a, b)))}
            for a, b in dict.fromkeys(list(old) + list(new))]
    for label, key in (("Total spend (AED)", "total_spend_aed"), ("Extra profit (AED)", "total_incremental_profit_aed")):
        rows.append({"Item": label,
                     "Before": f"{before[key]:,.0f}" if before else "no plan",
                     "After": f"{after[key]:,.0f}" if after else "no plan"})
    return rows
