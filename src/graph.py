"""The LangGraph loop that runs Planner, Analyst and Critic.

route() picks the next node from the state, never from a task id:
  state["pending"]  a question for the human   -> human
  state["trigger"]  something unexpected       -> plan (Planner)
  otherwise         the next ready task, by its owner and kind:
      retrieve/query/simulate/optimise/compare -> analyst
      review -> critic     ask_user -> ask     finalise -> finalise

Guardrails in code, which no model reply can skip:
  - rules must be retrieved, and checked for conflicts, before the optimiser
    runs (whatever the task's kind) and before a review (missing -> code
    adds a retrieve task);
  - when no task can run, the Planner is asked once; after that, code adds
    the missing steps itself, at most MAX_CODE_ADDITIONS times;
  - an infeasible optimiser result is always shown to the user, with the
    smallest relaxation;
  - finalise needs a review that approved exactly this plan (missing ->
    code adds a review task), and the code checks are run again;
  - files are written only in the human node, on "approve";
  - the model call cap lives in src.llm.

build_graph(no_critic=True) is an ablation for evaluation only: reviews
pass without the Critic, but rules are still required before optimising
and before finalise.

Only the human node calls interrupt(), and it does so before any side
effect, so LangGraph replaying it on resume is safe.
"""

import json
import os
import re
from datetime import date

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from src import analyst, critic, diagnose, llm, planner
from src.faults import FaultInjector
from src.rag import NOT_FOUND
from src.state import AgentState, diff_tasks, trace_entry
from src.tool_calls import check_call, check_output
from src.tools.database import QueryNotAllowed, query
from src.tools.documents import write_docx, write_ics
from src.tools.simulator import InvalidSimulatorInput

MARGIN_FLOOR_DEFAULT = 25.0
# section title (without its number) -> rule it states
RULE_SECTIONS = {"Maximum discount depth": "max_discount_pct", "Floor definition": "margin_floor_pct"}
RULE_QUESTIONS = ["What is the maximum discount depth allowed?", "What is the gross margin floor?"]
MAX_CODE_ADDITIONS = 3
BAD_CALL = (InvalidSimulatorInput, QueryNotAllowed, KeyError, TypeError, ValueError)


def next_actionable_task(tasks):
    by_id = {t["id"]: t for t in tasks}
    for t in tasks:
        if t["status"] == "pending" and all(by_id[d]["status"] in ("done", "dropped") for d in t["depends_on"]):
            return t
    return None


def route(state):
    if state["done"]:
        return "end"
    if state["pending"]:
        return "human"
    if state["trigger"]:
        return "plan"
    task = next_actionable_task(state["tasks"])
    if task is None:
        return "stuck"
    return task["owner"] if task["owner"] != "planner" else task["kind"]


def _mark(tasks, task_id, status):
    return [dict(t, status=status) if t["id"] == task_id else dict(t) for t in tasks]


def _entry(state, agent, action, **kw):
    return trace_entry(agent, action, state["plan_version"], **kw)


def _log(state, *entries):
    return state["trace"] + list(entries)


def _message(state, sender, recipient, text):
    return state["messages"] + [{"sender": sender, "recipient": recipient, "text": text}]


def _stop(state, reason, trace=None):
    """End the run and tell the user why."""
    trace = trace if trace is not None else state["trace"]
    entry = _entry(state, "planner", "stop", reason=reason)
    return {"done": True, "stop_reason": reason, "pending": None, "trigger": "", "trace": trace + [entry]}


def _plan_key(plan):
    return json.dumps(plan, sort_keys=True, default=str)


def _make_plan(promos):
    return {
        "promos": promos,
        "total_spend_aed": round(sum(p["promo_spend_aed"] for p in promos), 2),
        "total_incremental_profit_aed": round(sum(p["incremental_profit_aed"] for p in promos), 2),
    }


def _context(state, recipient):
    """What an agent is told: goal, constraints, rules, evidence and the
    recent messages addressed to it."""
    return {
        "goal": state["goal"],
        "constraints": state["constraints"],
        "rules": state["rules"],
        "evidence": [{"tool": e["source"], "result": str(e["data"])[:300]} for e in state["evidence"][-6:]],
        "messages": [m for m in state["messages"] if m["recipient"] == recipient][-4:],
        "proposed_plan": state["proposed_plan"],
    }


# ---------- reading the request ----------


def extract_node(state):
    e = planner.extract(state["user_message"])
    constraints = {
        "products": e.products, "retailers": e.retailers, "budget_aed": e.budget_aed,
        "margin_floor_pct": e.margin_floor_pct or MARGIN_FLOOR_DEFAULT, "start_date": e.start_date,
    }
    if not constraints["retailers"]:
        constraints["retailers"] = query("SELECT name FROM retailers")["name"].tolist()
    constraints.update(state.get("overrides", {}))
    update = {"goal": e.goal, "constraints": constraints, "trigger": "start"}
    missing = planner.missing_from_constraints(constraints)
    if missing:
        update["pending"] = {"type": "missing_info", "missing_fields": missing}
    update["trace"] = _log(state, _entry(state, "planner", "extract", reason="parsed goal and constraints"))
    return update


# ---------- planner ----------


def plan_node(state):
    context = dict(
        _context(state, "planner"), trigger=state["trigger"],
        tasks=[{k: t.get(k) for k in ("id", "kind", "status", "depends_on")} for t in state["tasks"]],
    )
    try:
        reply, tasks = planner.decide(context, state["tasks"])
    except planner.InvalidPlan as exc:
        entry = _entry(state, "planner", "invalid_plan", reason=f"{diagnose.PLAN_FAULT}: {exc}")
        return {"pending": {"type": "plan_help", "error": str(exc)}, "trace": _log(state, entry)}

    if reply.decision == "stop":
        return _stop(state, reply.reason)
    version = state["plan_version"] + (1 if tasks != state["tasks"] else 0)
    entry = trace_entry(
        "planner", reply.decision, version, reason=f"[{state['trigger']}] {reply.reason}",
        diff=diff_tasks(state["tasks"], tasks),
    )
    return {"tasks": tasks, "plan_version": version, "trigger": "", "trace": _log(state, entry)}


def stuck_node(state):
    """No task can run. Ask the Planner, once per run; after that, code
    adds what is missing."""
    asked = any((e["reason"] or "").startswith("[no runnable task]") for e in state["trace"])
    return _add_missing_tasks(state) if asked else {"trigger": "no runnable task"}


def _missing_kinds(state):
    """The steps still needed to reach an approved plan, in order."""
    if not state["proposed_plan"]:
        kinds = ["optimise", "review", "finalise"]
    elif state["review_ok"] != _plan_key(state["proposed_plan"]):
        kinds = ["review", "finalise"]
    else:
        return ["finalise"]
    return kinds if _have_rules(state) else ["retrieve"] + kinds


def _add_missing_tasks(state):
    """Drop the blocked tasks and append a chain that can run."""
    if sum(e["action"] == "add_missing" for e in state["trace"]) >= MAX_CODE_ADDITIONS:
        problems = [e["reason"] for e in state["trace"] if e["action"] in ("diagnose", "reject", "need_info")]
        why = problems[-1] if problems else "the tasks did not produce an approved plan"
        return _stop(state, f"no task can run, even after code added the missing steps "
                            f"{MAX_CODE_ADDITIONS} times. Last problem: {why}")
    tasks = [dict(t, status="dropped") if t["status"] == "pending" else dict(t) for t in state["tasks"]]
    previous = []
    for kind in _missing_kinds(state):
        extra = {"code_choice": CODE_CHOICES[kind]} if kind in CODE_CHOICES else {}
        task = dict(_guard_task(dict(state, tasks=tasks), kind, **extra), depends_on=previous)
        tasks.append(task)
        previous = [task["id"]]
    version = state["plan_version"] + 1
    entry = trace_entry("guardrail", "add_missing", version, reason="no task could run",
                        diff=diff_tasks(state["tasks"], tasks))
    return {"tasks": tasks, "plan_version": version, "trace": _log(state, entry)}


# ---------- analyst ----------


def _analyst_choice(state, task):
    """A task added by a code guardrail carries its own choice (no model call)."""
    if task.get("code_choice"):
        return task["code_choice"]["tool"], task["code_choice"]["arguments"], "required by a guardrail"
    context = dict(_context(state, "analyst"), task={k: task[k] for k in ("kind", "description", "why")})
    choice = analyst.choose_tool(context)
    return choice.tool, choice.arguments, choice.reason


def _run_with_recovery(state, tool, args, faults):
    """Run a tool; retry once, then try its substitute. Returns
    (result, citations, tool actually used, trace, failure counts).
    result is None if there is no way to get the information."""
    trace, failures = list(state["trace"]), dict(state["tool_failures"])
    while True:
        try:
            result, citations = analyst.run_tool(tool, args, state["constraints"], state["rules"], faults)
            return result, citations, tool, trace, failures
        except BAD_CALL:
            raise
        except Exception as exc:
            d = diagnose.diagnose(exc, {"tool": tool, "tool_failures": failures})
            failures[tool] = failures.get(tool, 0) + 1
            trace.append(_entry(state, "analyst", "diagnose", tool=tool, reason=f"{d.category}: {d.reason}"))
            if d.detail.get("action") == "retry":
                continue
            if tool not in analyst.SUBSTITUTES:
                return None, [], tool, trace, failures
            tool = analyst.SUBSTITUTES[tool]
            trace.append(_entry(state, "analyst", "substitute", tool=tool, reason=f"using {tool} instead"))


def _title(section):
    return section.split(". ", 1)[-1]


def _read_rules(state, hits):
    """Record the rules stated in retrieved sections. Returns (rules,
    conflicting sources the user has not settled yet)."""
    usable = [
        h for h in hits
        if _title(h["section"]) in RULE_SECTIONS
        and state["settled"].get(_title(h["section"])) in (None, h["doc"])
    ]
    conflict = analyst.conflicting_sources(usable)
    disputed = {c["section"] for c in conflict}
    rules = dict(state["rules"])
    for h in [h for h in usable if h["section"] not in disputed]:
        percent = float(re.search(r"(\d+(?:\.\d+)?)\s*%", h["text"]).group(1))
        rules[RULE_SECTIONS[_title(h["section"])]] = {"value": percent, "doc": h["doc"], "section": h["section"]}
    return rules, conflict


def analyst_node(state, faults):
    task = next_actionable_task(state["tasks"])
    if task["kind"] == "optimise":  # checked early to save a model call
        guard = _require_rules(state, task, "optimising")
        if guard:
            return guard
    failed = _mark(state["tasks"], task["id"], "failed")
    try:
        tool, args, reason = _analyst_choice(state, task)
        if tool == "need_info":
            check_call(tool, args)
            text = args.get("question") or reason
            return {
                "tasks": failed, "messages": _message(state, "analyst", "planner", text),
                "trigger": f"analyst needs information: {text}",
                "trace": _log(state, _entry(state, "analyst", "need_info", reason=text)),
            }
        if tool == "optimiser":  # the Analyst may pick it on any kind of task
            guard = _require_rules(state, task, "optimising")
            if guard:
                return guard
        result, citations, used, trace, failures = _run_with_recovery(state, tool, args, faults)
    except (llm.LLMError,) + BAD_CALL as exc:
        d = diagnose.diagnose(exc, {"bad_arguments": True})
        return {
            "tasks": failed, "trigger": d.reason[:300],
            "trace": _log(state, _entry(state, "analyst", "diagnose", reason=f"{d.category}: {d.reason[:300]}")),
        }

    if result is None:
        stopped = _stop(state, f"the {used} tool is down and nothing else gives the same information", trace)
        return dict(stopped, tasks=failed, tool_failures=failures)

    trace.append(_entry(state, "analyst", "run_tool", tool=used, arguments=args, result_summary=reason))
    update = {
        "tasks": _mark(state["tasks"], task["id"], "done"), "tool_failures": failures, "trace": trace,
        "evidence": state["evidence"] + [{"source": used, "summary": reason, "data": result, "citations": citations}],
    }
    if used == "doc_reader":
        update["trigger"] = "tool fallback: rag is down, the documents were read directly"

    if used in ("rag", "doc_reader"):
        if result == NOT_FOUND:
            update["trigger"] = f"unexpected result: nothing found for {args}"
            return update
        update["rules"], conflict = _read_rules(state, result)
        if conflict:
            d = diagnose.diagnose(RuntimeError(), {"conflicting_sources": conflict})
            update["pending"] = {"type": "conflict", "sources": conflict}
            trace.append(_entry(state, "analyst", "diagnose", reason=f"{d.category}: {d.reason}"))
    elif used == "database" and not result:
        update["trigger"] = "unexpected result: the query returned no rows"
    elif used == "optimiser":
        if not result["feasible"]:
            d = diagnose.diagnose(RuntimeError(), {"infeasible_report": result})
            update["tasks"] = failed
            update["pending"] = {"type": "infeasible", "report": dict(result, message=_no_plan_message(result))}
            trace.append(_entry(state, "analyst", "diagnose", reason=f"{d.category}: {d.reason}"))
        else:
            update["proposed_plan"] = _make_plan(result["promos"])
            update["review_ok"] = ""
    elif used == "simulator" and args.get("propose"):
        update["proposed_plan"] = _make_plan(result)
        update["review_ok"] = ""
    return update


# ---------- guardrails ----------

# tool calls that code makes itself, with no model call
CODE_CHOICES = {
    "retrieve": {"tool": "rag", "arguments": {"questions": RULE_QUESTIONS}},
    "optimise": {"tool": "optimiser", "arguments": {}},  # bounded_args fills in the constraints
}


def _guard_task(state, kind, **extra):
    number = sum(1 for t in state["tasks"] if t["id"].startswith("guard_")) + 1
    return dict(
        id=f"guard_{kind}_{number}", kind=kind, owner=planner.OWNERS[kind], depends_on=[],
        status="pending", description=f"{kind} required by a guardrail", why="guardrail", **extra,
    )


def _add_task_before(state, task, new_task, reason):
    tasks = [dict(t) for t in state["tasks"]]
    position = [t["id"] for t in tasks].index(task["id"])
    tasks[position]["depends_on"] = tasks[position]["depends_on"] + [new_task["id"]]
    tasks.insert(position, new_task)
    version = state["plan_version"] + 1
    entry = trace_entry("guardrail", "add", version, reason=reason, diff=diff_tasks(state["tasks"], tasks))
    return {"tasks": tasks, "plan_version": version, "trace": _log(state, entry)}


def _have_rules(state):
    return set(RULE_SECTIONS.values()) <= set(state["rules"])


def _require_rules(state, task, step):
    """None if both policy rules are known. Rules are only recorded by
    _read_rules, which checks the retrieved sections for conflicts."""
    if _have_rules(state):
        return None
    if any(t.get("code_choice") == CODE_CHOICES["retrieve"] and t["status"] == "done" for t in state["tasks"]):
        return _stop(state, f"the policy rules could not be retrieved, so {step} cannot go ahead")
    return _add_task_before(state, task, _guard_task(state, "retrieve", code_choice=CODE_CHOICES["retrieve"]),
                            f"rules must be retrieved before {step}")


def _no_plan_message(report):
    relax = report.get("smallest_relaxation")
    change = f"{relax['field']} = {relax['new_value']}" if relax else "none found"
    return f"No valid plan exists: {report['reason']}. Smallest relaxation: {change}."


# ---------- critic ----------


def critic_node(state):
    task = next_actionable_task(state["tasks"])
    guard = _require_rules(state, task, "a review")
    if guard:
        return guard

    verdict = critic.review(
        state["proposed_plan"], state["constraints"], state["rules"], state["goal"], state["user_message"],
    )
    if verdict["approved"]:
        return {
            "tasks": _mark(state["tasks"], task["id"], "done"), "review_ok": _plan_key(state["proposed_plan"]),
            "trace": _log(state, _entry(state, "critic", "approve", reason=verdict["reason"])),
        }

    reason = verdict["reason"]
    messages = _message(state, "critic", "planner", reason)
    messages.append({"sender": "critic", "recipient": "analyst", "text": reason})
    update = {
        "tasks": _mark(state["tasks"], task["id"], "failed"), "rejections": state["rejections"] + 1,
        "messages": messages, "review_ok": "",
        "trace": _log(state, _entry(state, "critic", "reject", reason=reason)),
    }
    if update["rejections"] >= critic.MAX_REJECTIONS:
        update["pending"] = {
            "type": "escalate", "plan": state["proposed_plan"], "rejections": update["rejections"],
            "reason": reason, "can_override": not verdict["code_failed"], "task_id": task["id"],
        }
    else:
        update["trigger"] = f"critic rejected: {reason}"
    return update


def skip_review_node(state):
    """Stands in for the Critic when no_critic is set: no checks, no model call."""
    task = next_actionable_task(state["tasks"])
    entry = _entry(state, "guardrail", "skip_review", reason="no_critic is set")
    return {"tasks": _mark(state["tasks"], task["id"], "done"), "trace": _log(state, entry)}


# ---------- ask_user and finalise ----------


def ask_node(state):
    task = next_actionable_task(state["tasks"])
    return {"pending": {"type": "question", "question": task["description"], "task_id": task["id"]}}


def _mid_run_events(state, faults):
    """Fault events that arrive after a plan exists: a budget cut or a
    retailer dropping out. Returns (constraints, trigger, trace)."""
    constraints, trigger, trace = dict(state["constraints"]), "", list(state["trace"])
    plan = state["proposed_plan"]

    budget = faults.cut_budget(constraints["budget_aed"])
    if budget != constraints["budget_aed"]:
        text = f"budget cut from {constraints['budget_aed']} to {budget} AED"
        constraints["budget_aed"] = budget
        trace.append(_entry(state, "faults", "cut_budget", reason=text))
        if plan["total_spend_aed"] > budget:
            trigger = f"budget cut: {text}; the plan spends {plan['total_spend_aed']}"

    gone = faults.dropped_retailer()
    if gone:
        constraints["unavailable_retailers"] = constraints.get("unavailable_retailers", []) + [gone]
        trace.append(_entry(state, "faults", "drop_retailer", reason=f"{gone} is no longer available"))
        if any(p["retailer"] == gone for p in plan["promos"]):
            trigger = f"retailer dropped: {gone} is in the plan and is no longer available"
    return constraints, trigger, trace


def finalise_node(state, faults, no_critic):
    task = next_actionable_task(state["tasks"])
    plan = state["proposed_plan"]
    if not plan:
        return {"tasks": _mark(state["tasks"], task["id"], "failed"), "trigger": "guardrail: there is no proposed plan"}
    if no_critic:
        guard = _require_rules(state, task, "finalising")
        if guard:
            return guard
    constraints, trigger, trace = _mid_run_events(state, faults)
    if trigger:
        return {"constraints": constraints, "trigger": trigger, "review_ok": "", "proposed_plan": None, "trace": trace}
    if not no_critic and (
        state["review_ok"] != _plan_key(plan) or critic.code_check(plan, constraints, state["rules"])
    ):
        update = _add_task_before(state, task, _guard_task(state, "review"),
                                  "an approved review is required before finalise")
        return dict(update, constraints=constraints, trace=trace + update["trace"][-1:])
    return {
        "constraints": constraints, "trace": trace, "review_ok": _plan_key(plan),  # approval checks this
        "pending": {"type": "approval", "plan": plan, "task_id": task["id"]},
    }


# ---------- human ----------


def _write_files(state):
    check_call("documents", {"promos": state["proposed_plan"]["promos"]})
    promos = [dict(p, start_date=date.fromisoformat(p["start_date"])) for p in state["proposed_plan"]["promos"]]
    os.makedirs(state["out_dir"], exist_ok=True)
    ics = write_ics({"promos": promos}, os.path.join(state["out_dir"], "promo.ics"), approved=True)
    docx = write_docx({"promos": promos}, os.path.join(state["out_dir"], "promo.docx"), approved=True)
    check_output("documents", [ics, docx])
    return f"wrote {ics}, {docx}"


def _answer_missing_info(state, pending, answer):
    constraints = dict(state["constraints"], **answer)
    missing = planner.missing_from_constraints(constraints)
    entry = _entry(state, "user", "answer_missing", reason=f"{diagnose.MISSING_INFO}: supplied {list(answer)}")
    return {
        "constraints": constraints,
        "pending": {"type": "missing_info", "missing_fields": missing} if missing else None,
        "trace": _log(state, entry),
    }


def _answer_plan_help(state, pending, answer):
    if answer.get("decision") != "retry":
        return _stop(state, f"the Planner could not produce a valid plan: {pending['error']}")
    return {"pending": None, "messages": _message(state, "user", "planner", answer.get("note", "try again"))}


def _answer_question(state, pending, answer):
    constraints = dict(state["constraints"], **answer.get("constraints", {}))
    text = answer.get("answer", "")
    return {
        "pending": None, "constraints": constraints, "review_ok": "",
        "tasks": _mark(state["tasks"], pending["task_id"], "done"),
        "messages": _message(state, "user", "planner", text), "trigger": f"user answered: {text}",
        "trace": _log(state, _entry(state, "user", "answer", reason=text)),
    }


def _answer_conflict(state, pending, answer):
    chosen = [s for s in pending["sources"] if s["doc"] == answer.get("chosen_doc")]
    if not chosen:
        return {"pending": dict(pending, error="chosen_doc must be one of the listed documents")}
    source = chosen[0]
    title = _title(source["section"])
    rules = dict(state["rules"])
    rules[RULE_SECTIONS[title]] = {"value": source["value_pct"], "doc": source["doc"], "section": source["section"]}
    text = f"{source['doc']} applies: {title} is {source['value_pct']:g}%"
    return {
        "pending": None, "rules": rules, "settled": dict(state["settled"], **{title: source["doc"]}),
        "review_ok": "", "trigger": f"conflict settled: {text}",
        "trace": _log(state, _entry(state, "user", "resolve_conflict", reason=text)),
    }


def _answer_infeasible(state, pending, answer):
    relax = pending["report"].get("smallest_relaxation")
    if answer.get("decision") != "accept_relaxation" or not relax:
        return _stop(state, f"no feasible plan. {pending['report']['message']}")
    constraints = dict(state["constraints"], **{relax["field"]: relax["new_value"]})
    text = f"{relax['field']} is now {relax['new_value']}"
    return {
        "pending": None, "constraints": constraints, "review_ok": "", "trigger": f"relaxation accepted: {text}",
        "trace": _log(state, _entry(state, "user", "accept_relaxation", reason=text)),
    }


def _answer_escalate(state, pending, answer):
    """The user may override a goal-fit rejection, never a failed code
    check: for that they can only change a constraint or abandon."""
    kind = answer.get("decision")
    if kind == "abandon":
        return _stop(state, "the user abandoned after repeated rejections")
    if kind == "override_approve" and pending["can_override"]:
        return {
            "pending": None, "tasks": _mark(state["tasks"], pending["task_id"], "done"),
            "review_ok": _plan_key(state["proposed_plan"]),
            "trace": _log(state, _entry(state, "user", "override_approve", reason="overrode the goal-fit rejection")),
        }
    if kind == "new_constraints":
        constraints = dict(state["constraints"], **answer.get("constraints", {}))
        text = str(answer.get("constraints", {}))
        return {
            "pending": None, "constraints": constraints, "rejections": 0, "review_ok": "", "proposed_plan": None,
            "trigger": f"new constraints: {text}",
            "trace": _log(state, _entry(state, "user", "new_constraints", reason=text)),
        }
    text = f"{kind!r} refused: change a constraint or abandon"
    return {"pending": dict(pending, error=text), "trace": _log(state, _entry(state, "guardrail", "refuse", reason=text))}


def _answer_approval(state, pending, answer):
    kind = answer.get("decision")
    if kind == "approve" and state["review_ok"] == _plan_key(state["proposed_plan"]):
        entry = _entry(state, "user", "approve", reason="plan approved", result_summary=_write_files(state))
        return {
            "pending": None, "done": True, "tasks": _mark(state["tasks"], pending["task_id"], "done"),
            "approvals": state["approvals"] + [{"decision": "approve"}], "trace": _log(state, entry),
        }
    if kind == "edit":
        edits = answer.get("edits", {})
        return {
            "pending": None, "constraints": dict(state["constraints"], **edits), "review_ok": "",
            "proposed_plan": None, "trigger": f"user edit: {edits}",
            "approvals": state["approvals"] + [{"decision": "edit", "edits": edits}],
            "trace": _log(state, _entry(state, "user", "edit", reason=f"edited {list(edits)}")),
        }
    entry = _entry(state, "user", "reject", reason=answer.get("reason", "no reason given"))
    return {
        "pending": None, "done": True, "approvals": state["approvals"] + [{"decision": "reject"}],
        "trace": _log(state, entry),
    }


ANSWERS = {
    "missing_info": _answer_missing_info, "plan_help": _answer_plan_help, "question": _answer_question,
    "conflict": _answer_conflict, "infeasible": _answer_infeasible, "escalate": _answer_escalate,
    "approval": _answer_approval,
}


def human_node(state):
    pending = state["pending"]
    answer = interrupt(pending)
    return ANSWERS[pending["type"]](state, pending, answer)


# ---------- wiring ----------


def build_graph(faults=None, no_critic=False):
    """`faults` is bound as a closure because it is a live object that
    the checkpointer cannot save. `no_critic` is for evaluation only."""
    faults = faults or FaultInjector()
    nodes = {
        "extract": extract_node,
        "plan": plan_node,
        "analyst": lambda s: analyst_node(s, faults),
        "critic": skip_review_node if no_critic else critic_node,
        "ask_user": ask_node,
        "finalise": lambda s: finalise_node(s, faults, no_critic),
        "human": human_node,
        "stuck": stuck_node,
    }
    g = StateGraph(AgentState)
    targets = {name: name for name in nodes if name != "extract"}
    targets["end"] = END
    for name, node in nodes.items():
        g.add_node(name, node)
        g.add_conditional_edges(name, route, targets)
    g.set_entry_point("extract")
    return g.compile(checkpointer=MemorySaver()).with_config(recursion_limit=150)
