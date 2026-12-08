"""Command-line demo of the Planner/Analyst/Critic loop on a mock
model: `python -m src.run --mock [--goal NAME] [--fault NAME]`.

ScriptedBackend answers from fixed rules, so the task lists seen here
are written by hand; with a real model the Planner chooses them. The
human's answers are a fixed policy too.
"""

import argparse
import json
import tempfile
import uuid

from langgraph.types import Command

from src import llm
from src.faults import ALL_FAULTS, FaultInjector
from src.graph import build_graph
from src.planner import OWNERS
from src.state import new_state

PRODUCT = "Cocoa Dune Milk Classic 100g"
BOX = "Cocoa Dune Date & Almond Box 250g"
RULES_ARGS = {"questions": ["What is the maximum discount depth allowed?", "What is the gross margin floor?"]}

# name -> (user message, extraction reply, scripted task kinds)
GOALS = {
    "portfolio": (
        f"Find the best promos for {PRODUCT} and {BOX} at Oasis Grocer and Qwikstop, "
        "budget 12000 AED, starting 2026-03-01.",
        {"goal": "best promo portfolio", "products": [PRODUCT, BOX], "retailers": ["Oasis Grocer", "Qwikstop"],
         "budget_aed": 12000, "start_date": "2026-03-01"},
        ["retrieve", "optimise", "review", "finalise"],
    ),
    "check": (
        f"Check 20% off {PRODUCT} at Sahara Mart for 2 weeks, budget 8000 AED, starting 2026-03-01.",
        {"goal": "check one given promo", "products": [PRODUCT], "retailers": ["Sahara Mart"],
         "budget_aed": 8000, "start_date": "2026-03-01"},
        ["simulate", "review", "finalise"],
    ),
    "history": (
        f"Look at past sales and compare depths for {BOX} at Qwikstop, then plan. "
        "Budget 3000 AED, starting 2026-03-01.",
        {"goal": "use past sales and compare depths before planning", "products": [BOX], "retailers": ["Qwikstop"],
         "budget_aed": 3000, "start_date": "2026-03-01"},
        ["query", "retrieve", "compare", "optimise", "review", "finalise"],
    ),
}
# triggers after which the scripted Planner redoes the proposal
REDO = ("critic rejected", "budget cut", "retailer dropped", "user edit", "relaxation accepted",
        "new constraints", "no runnable task", "guardrail", "bad tool call", "analyst needs")


def tasks_for(kinds, prefix="t"):
    """A simple chain of tasks of the given kinds."""
    ids = [f"{prefix}{i}_{kind}" for i, kind in enumerate(kinds)]
    return [
        {"id": ids[i], "kind": kind, "description": kind, "owner": OWNERS[kind],
         "depends_on": ids[i - 1:i] if i else [], "why": f"{kind} is needed for this goal"}
        for i, kind in enumerate(kinds)
    ]


class ScriptedBackend:
    """A stand-in model for this demo. It reads the CONTEXT in each
    prompt and answers from fixed rules; it does not reason."""

    def __init__(self, goal="portfolio"):
        _, self.extraction, self.kinds = GOALS[goal]
        self.replans = 0

    def generate(self, prompt, tag):
        if tag == "planner.extract":
            return self.extraction
        context = json.loads(prompt.split("CONTEXT: ", 1)[1])
        if tag == "planner.plan":
            return self._plan(context)
        if tag == "analyst.choose":
            return _choose_reply(context)
        return {"fits_goal": True, "reason": "the plan covers what was asked"}

    def _plan(self, context):
        if context["trigger"] == "start":
            return {"decision": "add", "reason": "first plan", "tasks": tasks_for(self.kinds)}
        if not context["trigger"].startswith(REDO):
            return {"decision": "continue", "reason": "the remaining tasks still make sense"}
        self.replans += 1
        proposer = "simulate" if "simulate" in self.kinds else "optimise"
        tasks = tasks_for([proposer, "review", "finalise"], prefix=f"r{self.replans}_")
        return {"decision": "add", "reason": "redo the proposal", "tasks": tasks}


def _choose_reply(context):
    kind = context["task"]["kind"]
    c = context["constraints"]
    promo = {"product": c["products"][0], "retailer": c["retailers"][0], "discount_depth": 0.2,
             "weeks": 2, "display": False}
    if kind == "retrieve":
        return {"tool": "rag", "arguments": RULES_ARGS, "reason": "look up the policy rules"}
    if kind == "query":
        return {"tool": "database", "arguments": {"sql": "SELECT * FROM sales LIMIT 5"}, "reason": "look at past sales"}
    if kind == "simulate":
        return {"tool": "simulator", "arguments": {"promos": [promo], "propose": True}, "reason": "simulate the promo"}
    if kind == "compare":
        deeper = dict(promo, discount_depth=0.3)
        return {"tool": "compare", "arguments": {"promos": [promo, deeper]}, "reason": "compare two depths"}
    return {"tool": "optimiser", "arguments": {}, "reason": "search for the best portfolio"}


def answer_interrupt(payload):
    """The scripted human: keeps the run moving to completion."""
    kind = payload["type"]
    if kind == "conflict":
        return {"chosen_doc": "Discount Limits"}
    if kind == "infeasible":
        return {"decision": "accept_relaxation"}
    if kind == "escalate":
        return {"decision": "override_approve" if payload["can_override"] else "abandon"}
    if kind == "approval":
        return {"decision": "approve"}
    if kind == "question":
        return {"answer": "go ahead"}
    return {"decision": "stop"}


def _print_trace(trace):
    for e in trace:
        tool = f" tool={e['tool']}" if e.get("tool") else ""
        reason = e.get("reason") or e.get("result_summary") or ""
        print(f"[plan v{e['plan_version']}] {e['agent']}/{e['action']}{tool}: {reason}")


def run(fault_name, out_dir, max_calls=25, goal="portfolio"):
    # the demo faults the rag tool, and drops a retailer the portfolio uses
    faults = FaultInjector(fault=fault_name, crash_tool="rag", drop="Qwikstop", new_budget_aed=2000.0)
    model = llm.configure(ScriptedBackend(goal), max_calls=max_calls)
    app = build_graph(faults=faults)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    try:
        result = app.invoke(new_state(GOALS[goal][0], out_dir=out_dir), config=config)
        while "__interrupt__" in result:
            payload = result["__interrupt__"][0].value
            result = app.invoke(Command(resume=answer_interrupt(payload)), config=config)
    except llm.CallCapExceeded as exc:
        result = app.get_state(config).values
        print(f"stopped: {exc}")

    _print_trace(result.get("trace", []))
    print("tasks: " + " -> ".join(f"{t['kind']}({t['status']})" for t in result.get("tasks", [])))
    print(f"model calls: {model.calls}")
    return result


def main():
    parser = argparse.ArgumentParser(description="Run the promo-planning agent loop on the mock backend.")
    parser.add_argument("--mock", action="store_true", required=True, help="use the scripted mock model (the only backend this runner supports)")
    parser.add_argument("--goal", choices=list(GOALS), default="portfolio")
    parser.add_argument("--fault", choices=ALL_FAULTS, default=None, help="inject one failure from src.faults")
    parser.add_argument("--out-dir", default=None, help="where to write promo.ics/promo.docx if the plan is approved")
    parser.add_argument("--max-calls", type=int, default=25)
    args = parser.parse_args()

    out_dir = args.out_dir or tempfile.mkdtemp(prefix="tha3_run_")
    print(f"writing any approved plan files to {out_dir}")
    run(args.fault, out_dir, max_calls=args.max_calls, goal=args.goal)


if __name__ == "__main__":
    main()
