"""Analyst: for one task, picks a tool and its arguments (a model call,
tag "analyst.choose") and runs it. The tool itself is plain code, so
its output is a fact, not text the model made up.

The model may ask for tighter limits than the user's (a smaller budget,
a shallower discount) but never looser ones: bounded_args() clamps them.
It can also answer "need_info" to send a request to the Planner.

If the rag tool is permanently down, read_documents() reads the same
document sections directly (see SUBSTITUTES). No other tool has one.
"""

import json
import re

from src import llm
from src.rag import DEFAULT_KB_FOLDER, NOT_FOUND, build_index, load_sections
from src.schemas import AnalystChoice
from src.tool_calls import check_call, check_output
from src.tools.database import SCHEMA, query
from src.tools.holidays import holidays
from src.tools.optimiser import optimise
from src.tools.simulator import MAX_DISCOUNT, simulate_promo

SUBSTITUTES = {"rag": "doc_reader"}

_indexes = {}


def choose_tool(context):
    """One model call: which tool and arguments for this task."""
    prompt = (
        "You are the Analyst. Pick one tool for the task: database {sql}, rag {question}, "
        "simulator {promos: [{product, retailer, discount_depth, weeks, display}], propose}, "
        "compare {promos: [...]}, holidays {year} (UAE public holidays), optimiser {products, retailers, budget_aed, margin_floor_pct, max_discount}, "
        "or need_info {question} if the Planner must get more information first. "
        "Take the messages from the other agents into account.\n"
        f"Database tables and columns: {SCHEMA}\n"
        f"Reply with JSON matching {json.dumps(AnalystChoice.model_json_schema())}\n"
        f"CONTEXT: {json.dumps(context, default=str)}"
    )
    return llm.call(prompt, AnalystChoice, tag="analyst.choose")


def allowed_retailers(constraints):
    gone = constraints.get("unavailable_retailers", [])
    return [r for r in constraints["retailers"] if r not in gone]


def ceiling(rules):
    """The discount ceiling (fraction) from the retrieved rule, else the
    simulator's default."""
    rule = rules.get("max_discount_pct")
    return rule["value"] / 100 if rule else MAX_DISCOUNT


def margin_floor(constraints, rules):
    """The stricter of the user's floor and the policy floor."""
    rule = rules.get("margin_floor_pct")
    return max(constraints["margin_floor_pct"], rule["value"] if rule else 0)


def bounded_args(args, constraints, rules):
    """Optimiser arguments: the model's wishes, never looser than the
    constraints and retrieved rules."""
    products = [p for p in args.get("products", []) if p in constraints["products"]]
    retailers = allowed_retailers(constraints)
    wanted = [r for r in args.get("retailers", []) if r in retailers]
    return {
        "products": products or constraints["products"],
        "retailers": wanted or retailers,
        "budget_aed": min(args.get("budget_aed") or constraints["budget_aed"], constraints["budget_aed"]),
        "margin_floor_pct": max(args.get("margin_floor_pct") or 0, margin_floor(constraints, rules)),
        "max_discount": min(args.get("max_discount") or ceiling(rules), ceiling(rules)),
    }


def _simulate_all(promos, start_date, rules):
    results = []
    for p in promos:
        result = simulate_promo(
            p["product"], p["retailer"], p["discount_depth"], p["weeks"], p["display"],
            max_discount=ceiling(rules),
        )
        results.append(dict(result, start_date=p.get("start_date") or start_date))
    return results


def _search(question, extra_folder):
    if extra_folder not in _indexes:
        _indexes[extra_folder] = build_index(extra_folder)
    hits = _indexes[extra_folder].search(question)
    return [] if hits == NOT_FOUND else hits


def _words(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def read_documents(question, extra_folder):
    """Substitute for rag: read the files and rank sections by shared
    words, section title first."""
    sections = load_sections(DEFAULT_KB_FOLDER)
    if extra_folder:
        sections += load_sections(extra_folder)
    q = _words(question)
    sections.sort(key=lambda s: (len(q & _words(s["section"])), len(q & _words(s["text"]))), reverse=True)
    return sections[:3]


def run_tool(tool, args, constraints, rules, faults):
    """Check the call, run the tool, check what it returned. Returns
    (result, citations)."""
    check_call(tool, args)
    result, citations = _execute(tool, args, constraints, rules, faults)
    check_output(tool, result)
    return result, citations


def _execute(tool, args, constraints, rules, faults):
    faults.maybe_crash("simulator" if tool == "compare" else tool)

    if tool == "database":
        return query(args["sql"]).to_dict(orient="records"), []

    if tool in ("rag", "doc_reader"):
        search = _search if tool == "rag" else read_documents
        questions = args.get("questions") or [args["question"]]
        hits = [h for q in questions for h in search(q, faults.rag_extra_folder())]
        if not hits:
            return NOT_FOUND, []
        return hits, [{"doc": h["doc"], "section": h["section"]} for h in hits]

    if tool in ("simulator", "compare"):
        return _simulate_all(args["promos"], constraints["start_date"], rules), []

    if tool == "holidays":
        return holidays(args["year"]), []

    if tool == "optimiser":
        result = optimise(**bounded_args(args, constraints, rules))
        for p in result.get("promos", []):
            p["start_date"] = constraints["start_date"]
        return result, []

    raise ValueError(f"{tool} cannot be executed")


def conflicting_sources(hits):
    """Pure code: if two retrieved sections with the same title state
    different percentages, return them."""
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
