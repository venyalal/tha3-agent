"""Analyst: for one task, picks a tool and its arguments (an LLM call,
tag "analyst.choose"), runs it, and records the result as evidence
with its sources. The tool call itself is never an LLM call -- it is a
real function in src.tools.*, so its output is a fact, not text the
model made up.

Fault injection runs here, in exactly three places: right before the
chosen tool executes (crash_tool_once / crash_tool_always), when the
RAG index is built (add_conflicting_doc), and when the optimiser's
candidate retailer list is assembled (drop_retailer). See src.faults.
"""

import re

from src import llm
from src.rag import NOT_FOUND, build_index
from src.schemas import AnalystChoice
from src.tools.database import query
from src.tools.optimiser import optimise
from src.tools.simulator import simulate_promo, simulate_promo_distribution

_rag_index = None
_rag_extra_folder = None


def _get_rag_index(extra_folder):
    global _rag_index, _rag_extra_folder
    if _rag_index is None or _rag_extra_folder != extra_folder:
        _rag_index = build_index(extra_folder)
        _rag_extra_folder = extra_folder
    return _rag_index


def choose_tool(task_description, goal, constraints):
    """One LLM call: which tool and arguments for this task."""
    prompt = (
        f"Goal: {goal}\nConstraints: {constraints}\nTask: {task_description}\n"
        "Pick one tool (database, rag, simulator or optimiser) and its arguments."
    )
    return llm.call(prompt, AnalystChoice, tag="analyst.choose")


def run_tool(choice: AnalystChoice, faults):
    """Run the chosen tool for real and return (result, citations).
    `faults` is a src.faults.FaultInjector (use FaultInjector() for a
    no-op run)."""
    faults.maybe_crash(choice.tool)

    if choice.tool == "database":
        df = query(choice.arguments["sql"])
        return df.to_dict(orient="records"), []

    if choice.tool == "rag":
        index = _get_rag_index(faults.rag_extra_folder())
        hits = index.search(choice.arguments["question"])
        if hits == NOT_FOUND:
            return NOT_FOUND, []
        citations = [{"doc": h["doc"], "section": h["section"], "score": h["score"]} for h in hits]
        return hits, citations

    if choice.tool == "simulator":
        args = dict(choice.arguments)
        if "margin_floor_pct" in args:
            return simulate_promo_distribution(**args), []
        return simulate_promo(**args), []

    if choice.tool == "optimiser":
        args = dict(choice.arguments)
        args["retailers"] = faults.filter_retailers(args["retailers"])
        return optimise(**args), []

    raise ValueError(f"unknown tool: {choice.tool}")


def conflicting_sources(hits):
    """Pure code, no LLM: group retrieved sections by their exact
    section title (a genuine override document restates the same
    numbered section, e.g. "2. Maximum discount depth", with a
    different number) and, within one such group, if two sources state
    a different numeric value, return that group as a conflict.
    Comparing within a section title rather than across the whole
    top-k avoids a false conflict between two merely different rules
    that happen to both mention a percentage. Used after a "rag" tool
    call to decide whether to diagnose CONFLICT."""
    if not isinstance(hits, list):
        return []
    by_section = {}
    for h in hits:
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", h["text"])
        if m:
            by_section.setdefault(h["section"], []).append(
                {"doc": h["doc"], "section": h["section"], "value_pct": float(m.group(1))}
            )
    for section_hits in by_section.values():
        if len({f["value_pct"] for f in section_hits}) > 1:
            return section_hits
    return []


def analyse_task(task_description, goal, constraints, faults):
    """choose_tool() + run_tool(), packaged into one evidence record.
    Raises whatever run_tool raises (including fault-injected crashes)
    so the caller can diagnose it; evidence is only built on success."""
    choice = choose_tool(task_description, goal, constraints)
    result, citations = run_tool(choice, faults)
    evidence = {
        "source": choice.tool,
        "summary": choice.reason,
        "data": result,
        "citations": citations,
    }
    return evidence, choice
