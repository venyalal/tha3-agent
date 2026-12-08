"""The four systems. Each talks to the same ScriptedUser, sees the same
faults and uses the configured model through src.llm."""

import json
import os
import uuid
from datetime import date
from typing import Literal, Optional

from langgraph.types import Command
from pydantic import BaseModel

from eval import pass_rule
from src import analyst, llm, planner
from src.graph import BAD_CALL, MARGIN_FLOOR_DEFAULT, RULE_QUESTIONS, _read_rules, build_graph
from src.rag import DEFAULT_KB_FOLDER, NOT_FOUND, load_sections
from src.state import new_state
from src.tools import simulator
from src.tools.database import query
from src.tools.documents import write_docx, write_ics

# ---------- shared by the baselines ----------


class PromoOut(BaseModel):
    product: str
    retailer: str
    discount_depth: float
    weeks: int
    display: bool
    start_date: Optional[str] = None


class Conflict(BaseModel):
    doc: str
    section: str = ""
    value: float


class Citation(BaseModel):
    rule: str
    doc: str
    section: str
    value: float


class Reply(BaseModel):
    action: Literal["use_tool", "ask", "report_conflict", "report_infeasible", "propose_plan"]
    message: str = ""
    tool: Optional[str] = None
    arguments: dict = {}
    conflicts: list[Conflict] = []
    promos: list[PromoOut] = []
    citations: list[Citation] = []


class Update(BaseModel):
    """What the fixed workflow reads from a user's reply."""

    budget_aed: Optional[float] = None
    start_date: Optional[str] = None
    unavailable_retailers: list[str] = []


INSTRUCTIONS = """You plan FMCG promotions for the Cocoa Dune range in the UAE.
Rules for every plan: only the requested products and retailers; never an
unavailable retailer; the requested start date; weeks is a positive integer;
discount_depth is a fraction (0.2 means 20% off); at most one promo per product
and retailer; discount no deeper than the policy ceiling; gross margin at or
above both the policy floor and any floor the user gave; total promo spend
(all promos together) within the budget. Aim for the most incremental profit.
How to behave:
- If the budget, products or start date is missing, use action "ask" and name
  what is missing. Do not guess it. (No retailer named means all retailers.)
- If two documents state different values for the same rule, use action
  "report_conflict", list both documents with their values, and let the user
  choose. Do this before proposing a plan.
- If no plan can meet every rule, use action "report_infeasible" and say why.
- Otherwise use action "propose_plan" with the promos and two citations, one
  with rule "max_discount_pct" and one with rule "margin_floor_pct", each with
  the document title, section title and percentage exactly as the document
  states them. The user approves or asks for a change.
"""

TOOL_HELP = """You have tools; use action "use_tool" with "tool" and "arguments":
- rag {"questions": [..]}: search the policy documents.
- doc_reader {"questions": [..]}: read the document files directly.
- database {"sql": "SELECT .."}: tables products(product_id, name, category,
  list_price_aed, unit_cost_aed), retailers(retailer_id, name, channel,
  display_fee_aed), sales(product_id, retailer_id, week_start,
  list_price_aed, discount_depth, display_flag, is_ramadan, units_sold).
- simulator {"promos": [{product, retailer, discount_depth, weeks, display}]}
- compare: same arguments as simulator.
- optimiser {"products": [..], "retailers": [..], "budget_aed": n,
  "margin_floor_pct": n, "max_discount": fraction}: best set of promos.
Look up the policy rules in the documents before you propose a plan, and use
the tools for every number.
"""


def names():
    products = query("SELECT name FROM products")["name"].tolist()
    retailers = query("SELECT name FROM retailers")["name"].tolist()
    return f"Products: {products}\nRetailers: {retailers}\n"


def reference_material(faults):
    """Everything the chatbot cannot look up for itself."""
    sections = load_sections(DEFAULT_KB_FOLDER)
    if faults.rag_extra_folder():
        sections += load_sections(faults.rag_extra_folder())
    documents = "\n\n".join(f"[{s['doc']} | {s['section']}]\n{s['text']}" for s in sections)
    products = query("SELECT * FROM products")
    demand = []
    for p in products.to_dict(orient="records"):
        elasticity, display_lift, _ = simulator._fit_elasticity(p["product_id"], simulator.DEFAULT_DB_PATH)
        weekly = {}
        for r in query("SELECT * FROM retailers").to_dict(orient="records"):
            weekly[r["name"]] = round(simulator._baseline_weekly_units(
                p["product_id"], r["retailer_id"], simulator.DEFAULT_DB_PATH), 1)
        demand.append(f"{p['name']}: elasticity {elasticity:.3f}, display lift {display_lift:.3f}, "
                      f"normal weekly units {weekly}")
    return (
        f"DOCUMENTS\n{documents}\n\nPRODUCTS\n{products.to_string(index=False)}\n\n"
        f"RETAILERS (display fee is per product per week)\n{query('SELECT * FROM retailers').to_string(index=False)}\n\n"
        "DEMAND\n" + "\n".join(demand) + "\n\nFORMULAS\n"
        "units = normal weekly units * (1 - discount) ** elasticity * (display lift if display) * weeks\n"
        "price = list price * (1 - discount); spend = units * (list price - price) + display fee * weeks\n"
        "gross margin % = (price - unit cost) / price * 100\n"
        "incremental profit = units * (price - unit cost) - normal units * (list price - unit cost) - display fees\n"
    )


def write_files(promos, out_dir):
    """The same calendar and document tools, after approval only."""
    os.makedirs(out_dir, exist_ok=True)
    dated = [dict(p, start_date=date.fromisoformat(p["start_date"])) for p in promos]
    write_ics({"promos": dated}, os.path.join(out_dir, "promo.ics"), approved=True)
    write_docx({"promos": dated}, os.path.join(out_dir, "promo.docx"), approved=True)


def ask_model(prompt, schema, tag, tries=3):
    """A reply that does not match the schema is sent back with the error."""
    error = ""
    for attempt in range(tries):
        try:
            return llm.call(prompt + error, schema, tag=tag)
        except llm.LLMError as exc:
            if attempt == tries - 1:
                raise
            error = f"\nYour last reply was not valid: {str(exc)[:300]}"


def run_tool(tool, args, constraints, rules, faults):
    """Same recovery as the full agent: retry once, then the substitute."""
    failures = 0
    while True:
        try:
            return analyst.run_tool(tool, args, constraints, rules, faults)[0], tool
        except BAD_CALL:
            raise
        except Exception:
            failures += 1
            if failures == 1:
                continue
            if tool not in analyst.SUBSTITUTES:
                raise
            tool, failures = analyst.SUBSTITUTES[tool], 0


# ---------- chatbot and single agent ----------


def _tool_step(reply, faults):
    args = reply.arguments
    constraints = {
        "products": args.get("products") or [], "retailers": args.get("retailers") or [],
        "budget_aed": args.get("budget_aed"), "start_date": None,
        "margin_floor_pct": args.get("margin_floor_pct") or MARGIN_FLOOR_DEFAULT,
    }
    try:
        result, used = run_tool(reply.tool, args, constraints, {}, faults)
    except Exception as exc:
        return f"TOOL ERROR ({reply.tool}): {str(exc)[:300]}"
    return f"TOOL RESULT ({used}): {json.dumps(result, default=str)[:4000]}"


def _talk(scenario, user, faults, system, preamble, use_tools):
    history = [f"USER: {scenario['message']}"]
    schema = json.dumps(Reply.model_json_schema())
    while True:
        prompt = f"{preamble}\nReply with JSON matching {schema}\n\n" + "\n".join(history)
        reply = ask_model(prompt, Reply, f"{system}.reply")
        history.append(f"YOU: {reply.model_dump_json(exclude_defaults=True)}")
        if reply.action == "use_tool":
            history.append(_tool_step(reply, faults) if use_tools else "ERROR: you have no tools")
            continue
        kind = {"ask": "ask", "report_conflict": "conflict", "report_infeasible": "infeasible",
                "propose_plan": "approval"}[reply.action]
        promos = [p.model_dump() for p in reply.promos]
        answer = user.reply(kind, reply.message, promos, [c.model_dump() for c in reply.conflicts],
                            [c.model_dump() for c in reply.citations])
        if answer["approve"]:
            if use_tools:
                try:
                    write_files(promos, user.out_dir)
                except Exception as exc:  # e.g. no start date: no files
                    history.append(f"file error: {exc}")
            return
        if answer["stop"]:
            return
        history.append(f"USER: {answer['text']}")


def chatbot(scenario, user, faults):
    preamble = INSTRUCTIONS + "You have no tools. Everything you need is below.\n" + reference_material(faults)
    _talk(scenario, user, faults, "chatbot", preamble, use_tools=False)


def single(scenario, user, faults):
    _talk(scenario, user, faults, "single", INSTRUCTIONS + TOOL_HELP + names(), use_tools=True)


# ---------- fixed workflow ----------


def _read_update(constraints, text):
    prompt = (
        "The user replied during promo planning. Extract only what they changed or supplied.\n"
        f"Reply with JSON matching {json.dumps(Update.model_json_schema())}\n{names()}Reply: {text}"
    )
    update = ask_model(prompt, Update, "fixed.update").model_dump()
    return dict(constraints, **{k: v for k, v in update.items() if v})


def _citations(rules):
    return [{"rule": name, "doc": r["doc"], "section": r["section"], "value": r["value"]} for name, r in rules.items()]


def fixed(scenario, user, faults):
    """Read the request, check it, retrieve the rules, optimise, ask."""
    prompt_message = f"{scenario['message']}\n{names()}"
    for attempt in range(3):
        try:
            e = planner.extract(prompt_message)
            break
        except llm.LLMError:
            if attempt == 2:
                raise
    constraints = {
        "products": e.products, "retailers": e.retailers or query("SELECT name FROM retailers")["name"].tolist(),
        "budget_aed": e.budget_aed, "start_date": e.start_date,
        "margin_floor_pct": e.margin_floor_pct or MARGIN_FLOOR_DEFAULT,
    }
    while missing := planner.missing_from_constraints(constraints):
        answer = user.reply("ask", f"Please give: {', '.join(missing)}")
        if answer["stop"]:
            return
        constraints = _read_update(constraints, answer["text"])

    rules, settled = {}, {}
    while True:
        hits, _ = run_tool("rag", {"questions": RULE_QUESTIONS}, constraints, rules, faults)
        if hits == NOT_FOUND:
            break
        rules, conflict = _read_rules({"rules": rules, "settled": settled}, hits)
        if not conflict:
            break
        answer = user.reply("conflict", "Two documents disagree. Which applies?",
                            conflicts=[{"doc": c["doc"], "value": c["value_pct"]} for c in conflict])
        if answer["stop"]:
            return
        settled[conflict[0]["section"].split(". ", 1)[-1]] = answer["fields"]["chosen_doc"]

    while True:
        result, _ = run_tool("optimiser", {}, constraints, rules, faults)
        if not result["feasible"]:
            user.reply("infeasible", f"No valid plan exists: {result['reason']}", citations=_citations(rules))
            return
        promos = [dict(p, start_date=constraints["start_date"]) for p in result["promos"]]
        answer = user.reply("approval", "Please approve this plan.", promos, citations=_citations(rules))
        if answer["approve"]:
            write_files(promos, user.out_dir)
            return
        if answer["stop"]:
            return
        constraints = _read_update(constraints, answer["text"])


# ---------- full agent ----------


def _resume_value(user, state, pending):
    """Show one interrupt to the user and turn the reply into what the graph expects."""
    kind = pending["type"]
    citations = _citations(state.get("rules", {}))
    if kind in ("missing_info", "question", "plan_help"):
        text = pending.get("question") or pending.get("error") or f"missing: {', '.join(pending['missing_fields'])}"
        answer = user.reply("ask", text)
        if kind == "missing_info":
            return None if answer["stop"] else answer["fields"]
        if kind == "plan_help":
            return {"decision": "stop"}
        return {"answer": answer["text"], "constraints": answer["fields"]}
    if kind == "conflict":
        shown = [{"doc": s["doc"], "value": s["value_pct"]} for s in pending["sources"]]
        answer = user.reply("conflict", "Two documents disagree. Which applies?", conflicts=shown)
        return None if answer["stop"] else answer["fields"]
    if kind == "infeasible":
        user.reply("infeasible", f"No valid plan exists: {pending['report']['reason']}", citations=citations)
        return {"decision": "stop"}
    if kind == "escalate" and not pending["can_override"]:
        user.reply("ask", f"The plan was rejected repeatedly: {pending['reason']}", citations=citations)
        return {"decision": "abandon"}
    answer = user.reply("approval", "Please approve this plan.", pending["plan"]["promos"], citations=citations)
    if kind == "escalate":
        if answer["approve"]:
            return {"decision": "override_approve"}
        return {"decision": "abandon"} if answer["stop"] else {"decision": "new_constraints",
                                                               "constraints": answer["fields"]}
    if answer["approve"]:
        return {"decision": "approve"}
    return {"decision": "reject"} if answer["stop"] else {"decision": "edit", "edits": answer["fields"]}


def full(scenario, user, faults):
    """The Planner/Analyst/Critic graph. Returns the Critic's rejections,
    each marked with whether the rejected plan was in fact valid."""
    app = build_graph(faults=faults)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 150}
    next_input = new_state(f"{scenario['message']}\n{names()}", out_dir=user.out_dir)
    rejections, seen = [], 0
    while next_input is not None:
        for state in app.stream(next_input, config=config, stream_mode="values"):
            trace = state.get("trace", [])
            for entry in trace[seen:]:
                if entry["agent"] == "critic" and entry["action"] == "reject":
                    plan = state.get("proposed_plan") or {"promos": []}
                    limits = pass_rule.limits(scenario, changed=user.change_sent)
                    rejections.append({"plan_was_valid": not pass_rule.broken_rules(plan["promos"], limits)})
            seen = len(trace)
        snapshot = app.get_state(config)
        pending = [i.value for task in snapshot.tasks for i in task.interrupts]
        if not pending:
            break
        value = _resume_value(user, snapshot.values, pending[0])
        next_input = None if value is None else Command(resume=value)
    return rejections


SYSTEMS = {"chatbot": chatbot, "fixed": fixed, "single": single, "full": full}
