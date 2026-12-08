"""Command-line demo of the full Planner/Analyst/Critic loop on the
mock LLM backend: `python -m src.run --mock [--fault NAME]`.

The "LLM" here is a ScriptedBackend that reads the prompt text (every
prompt in src.planner.extract / src.analyst.choose_tool embeds the
current task description and constraints) and answers accordingly, so
it keeps giving sensible replies no matter how many times a step is
retried or how the constraints have changed since the last call -- the
same prompt-in, structured-reply-out contract a real model would see.

Every interrupt (missing info, a source conflict, an infeasible goal,
a critic escalation, the final approval) is answered here by a small
fixed policy standing in for the human; this is a CLI demo, not the
Streamlit app, so there is no real back-and-forth.
"""

import argparse
import ast
import re
import tempfile
import uuid

from langgraph.types import Command

from src import llm
from src.faults import ALL_FAULTS, FaultInjector
from src.graph import build_graph
from src.state import new_state

PRODUCT = "Cocoa Dune Milk Classic 100g"
ALL_RETAILERS = ["Sahara Mart", "Oasis Grocer", "Qwikstop"]

USER_MESSAGE = (
    f"Plan a promo for {PRODUCT} at Sahara Mart and Oasis Grocer, "
    "budget 4000 AED, margin floor 25%, starting 2026-03-01."
)

EXTRACTION_REPLY = {
    "goal": "plan a promo for Cocoa Dune Milk Classic 100g",
    "products": [PRODUCT],
    "retailers": ["Sahara Mart", "Oasis Grocer"],
    "budget_aed": 4000,
    "margin_floor_pct": 25.0,
    "start_date": "2026-03-01",
    "missing_fields": [],
}


class ScriptedBackend:
    """A stand-in LLM for this CLI demo. See module docstring."""

    def __init__(self, extraction_reply):
        self.extraction_reply = extraction_reply

    def generate(self, prompt, tag):
        if tag == "planner.extract":
            return self.extraction_reply
        if tag == "analyst.choose":
            return _choose_reply(prompt)
        raise llm.LLMError(f"the demo runner has no scripted reply for tag {tag!r}")


def _constraints_from_prompt(prompt):
    m = re.search(r"Constraints: (\{.*\})\nTask:", prompt)
    return ast.literal_eval(m.group(1)) if m else {}


def _choose_reply(prompt):
    task = re.search(r"Task: (.*)", prompt).group(1).strip()
    constraints = _constraints_from_prompt(prompt)

    if "rules" in task or task.endswith(" rag"):
        return {
            "tool": "rag", "arguments": {"question": "What is the maximum discount depth allowed?"},
            "reason": "check the discount ceiling before optimising",
        }
    if "past promo results" in task:
        return {
            "tool": "rag", "arguments": {"question": "What were past promo results?"},
            "reason": "check past promo performance",
        }
    return {
        "tool": "optimiser",
        "arguments": {
            "products": constraints.get("products") or [PRODUCT],
            "retailers": constraints.get("retailers") or ALL_RETAILERS,
            "budget_aed": constraints.get("budget_aed", 4000),
            "margin_floor_pct": constraints.get("margin_floor_pct", 25.0),
        },
        "reason": "search for the best feasible promo under the current budget and margin floor",
    }


def _answer_interrupt(payload):
    """The scripted human policy for this demo: always keep the run
    moving to completion (answer missing fields, accept a relaxation,
    override an escalation, approve the final plan)."""
    kind = payload["type"]
    if kind == "missing_info":
        answers = {"budget_aed": 4000, "products": [PRODUCT], "start_date": "2026-03-01"}
        return {f: answers[f] for f in payload["missing_fields"] if f in answers}
    if kind == "conflict":
        return {"decision": "keep_primary_policy_document", "note": "docs_kb takes precedence over an unapproved draft"}
    if kind == "infeasible":
        return {"decision": "accept_relaxation"}
    if kind == "escalate":
        return {"decision": "override_approve"}
    if kind == "approval":
        return {"decision": "approve"}
    raise ValueError(f"the demo runner cannot answer interrupt type {kind!r}")


def _print_trace(trace):
    for e in trace:
        tool = f" tool={e['tool']}" if e.get("tool") else ""
        reason = e.get("reason") or e.get("result_summary") or ""
        print(f"[plan v{e['plan_version']}] {e['agent']}/{e['action']}{tool}: {reason}")


def run(fault_name, out_dir, max_calls=25):
    faults = FaultInjector(fault=fault_name, crash_tool="rag")
    retailers = ALL_RETAILERS if fault_name == "drop_retailer" else ["Sahara Mart", "Oasis Grocer"]
    extraction_reply = dict(EXTRACTION_REPLY, retailers=retailers)

    llm.configure(ScriptedBackend(extraction_reply), max_calls=max_calls)
    app = build_graph(faults=faults)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    state = new_state(USER_MESSAGE, out_dir=out_dir)
    result = app.invoke(state, config=config)
    try:
        while "__interrupt__" in result:
            payload = result["__interrupt__"][0].value
            result = app.invoke(Command(resume=_answer_interrupt(payload)), config=config)
    except llm.CallCapExceeded as exc:
        result = app.get_state(config).values
        print(f"stopped: {exc}")

    _print_trace(result.get("trace", []))
    return result


def main():
    parser = argparse.ArgumentParser(description="Run the promo-planning agent loop on the mock backend.")
    parser.add_argument("--mock", action="store_true", required=True, help="use the scripted mock LLM (the only backend this runner supports)")
    parser.add_argument("--fault", choices=ALL_FAULTS, default=None, help="inject one failure from src.faults")
    parser.add_argument("--out-dir", default=None, help="where to write promo.ics/promo.docx if the plan is approved")
    parser.add_argument("--max-calls", type=int, default=25)
    args = parser.parse_args()

    out_dir = args.out_dir or tempfile.mkdtemp(prefix="tha3_run_")
    print(f"writing any approved plan files to {out_dir}")
    run(args.fault, out_dir, max_calls=args.max_calls)


if __name__ == "__main__":
    main()
