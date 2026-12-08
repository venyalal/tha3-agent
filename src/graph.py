"""The LangGraph loop that runs Planner, Analyst and Critic to a plan,
pausing at every point a human needs to be in the loop.

Node map (see build_graph()'s wiring for the exact edges):
  extract        one LLM call: user message -> goal + constraints
  ask_missing    interrupt(): ask for budget/products/start_date
  build_graph    plain code: build the initial task graph (src.planner)
  analyst_step   run the next Analyst task; on failure, diagnose and
                 either retry it, fall back, or hand off to the Planner
  planner_step   handle a "conflict_" or "relax_" task (interrupt)
  critic_step    plain code: independent review of the proposed plan
  escalate       interrupt(): shown after 3 critic rejections
  human_approval interrupt(): approve / edit / reject the final plan;
                 approve is the only path that writes .ics/.docx

Every node that pauses calls interrupt() as the very first thing it
does, with no LLM call or other side effect before it in the same
node -- so replaying that node on resume (how LangGraph's interrupt
works) never double-runs a side effect or double-consumes a scripted
mock reply.

A single `route()` function decides what runs next, by looking at
which task in state["tasks"] is next up (see next_actionable_task).
"""

import os
from datetime import date

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from src import analyst, critic, diagnose, llm, planner
from src.faults import FaultInjector
from src.state import AgentState, diff_tasks, trace_entry
from src.tools.database import query
from src.tools.documents import write_docx, write_ics

MARGIN_FLOOR_DEFAULT = 25.0


def next_actionable_task(tasks):
    by_id = {t["id"]: t for t in tasks}
    for t in tasks:
        if t["status"] != "pending":
            continue
        if all(by_id[d]["status"] in ("done", "dropped") for d in t["depends_on"]):
            return t
    return None


def route(state):
    if state.get("done"):
        return "end"
    task = next_actionable_task(state["tasks"])
    if task is None:
        return "end"
    if task["id"] == "t5_finalize":
        return "human_approval"
    if task["id"].startswith("escalate_"):
        return "escalate"
    if task["owner"] == "critic":
        return "critic_step"
    if task["owner"] == "analyst":
        return "analyst_step"
    return "planner_step"


_ROUTE_MAP = {
    "analyst_step": "analyst_step",
    "planner_step": "planner_step",
    "critic_step": "critic_step",
    "escalate": "escalate",
    "human_approval": "human_approval",
    "end": END,
}


# ---------- extract / ask_missing / build_graph ----------


def extract_node(state):
    extraction = planner.extract(state["user_message"])
    constraints = {
        "products": extraction.products,
        "retailers": extraction.retailers,
        "budget_aed": extraction.budget_aed,
        "margin_floor_pct": extraction.margin_floor_pct,
        "start_date": extraction.start_date,
    }
    entry = trace_entry("planner", "extract", 0, reason="parsed goal and constraints from the user message")
    return {"goal": extraction.goal, "constraints": constraints, "trace": state["trace"] + [entry]}


def route_after_extract(state):
    return "ask_missing" if planner.missing_from_constraints(state["constraints"]) else "build_graph"


def ask_missing_node(state):
    missing = planner.missing_from_constraints(state["constraints"])
    answers = interrupt({"type": "missing_info", "missing_fields": missing})
    constraints = dict(state["constraints"])
    constraints.update(answers)
    entry = trace_entry("planner", "ask_user", 0, reason=f"asked for {missing}", result_summary=str(answers))
    return {"constraints": constraints, "trace": state["trace"] + [entry]}


def build_graph_node(state):
    constraints = dict(state["constraints"])
    if not constraints.get("retailers"):
        constraints["retailers"] = query("SELECT name FROM retailers")["name"].tolist()
    if not constraints.get("margin_floor_pct"):
        constraints["margin_floor_pct"] = MARGIN_FLOOR_DEFAULT
    tasks = planner.build_task_graph(constraints)
    entry = trace_entry("planner", "build_task_graph", 1, diff=diff_tasks([], tasks))
    return {"constraints": constraints, "tasks": tasks, "plan_version": 1, "trace": state["trace"] + [entry]}


# ---------- analyst ----------


def _apply_diagnosis(state, task, diagnosis, failed_tool=None):
    """TOOL_FAULT's first failure resets the *same* task to pending and
    lets the Analyst choose again (the mock or model may pick a
    different tool the second time -- that is the "retry"). A second
    failure of the same tool is the "fallback": the task is marked
    "dropped" instead of retried again, so next_actionable_task treats
    its dependents as unblocked and the run proceeds without that
    evidence, rather than retrying forever. Every other category adds
    a new task via planner.revise()."""
    old_tasks = state["tasks"]
    tool_failures = dict(state["tool_failures"])
    tasks = [dict(t) for t in old_tasks]

    if diagnosis.category == diagnose.TOOL_FAULT:
        tool_failures[failed_tool] = tool_failures.get(failed_tool, 0) + 1
        new_status = "pending" if diagnosis.detail.get("action") == "retry" else "dropped"
        for t in tasks:
            if t["id"] == task["id"]:
                t["status"] = new_status
    else:
        for t in tasks:
            if t["id"] == task["id"]:
                t["status"] = "failed"
        tasks = planner.revise(tasks, diagnosis)

    plan_version = state["plan_version"] + 1
    entry = trace_entry(
        "planner", "revise", plan_version, reason=diagnosis.reason, diff=diff_tasks(old_tasks, tasks),
    )
    return {
        "tasks": tasks,
        "tool_failures": tool_failures,
        "plan_version": plan_version,
        "trace": state["trace"] + [entry],
    }


def analyst_step(state, faults):
    task = next_actionable_task(state["tasks"])

    try:
        choice = analyst.choose_tool(task["description"], state["goal"], state["constraints"])
    except llm.CallCapExceeded:
        raise
    except Exception as exc:
        d = diagnose.diagnose(exc, {"tool": "llm", "tool_failures": state["tool_failures"]})
        return _apply_diagnosis(state, task, d, failed_tool="llm")

    try:
        result, citations = analyst.run_tool(choice, faults)
    except Exception as exc:
        d = diagnose.diagnose(exc, {"tool": choice.tool, "tool_failures": state["tool_failures"]})
        return _apply_diagnosis(state, task, d, failed_tool=choice.tool)

    if choice.tool == "rag" and result != "not found":
        conflicts = analyst.conflicting_sources(result)
        if conflicts:
            d = diagnose.diagnose(
                RuntimeError("conflicting sources"),
                {"conflicting_sources": conflicts, "origin_task_id": task["id"]},
            )
            return _apply_diagnosis(state, task, d)

    if choice.tool == "optimiser" and not result["feasible"]:
        d = diagnose.diagnose(RuntimeError("no feasible plan"), {"infeasible_report": result})
        return _apply_diagnosis(state, task, d)

    tasks = [dict(t) for t in state["tasks"]]
    for t in tasks:
        if t["id"] == task["id"]:
            t["status"] = "done"
    evidence = state["evidence"] + [{
        "source": choice.tool, "summary": choice.reason, "data": result, "citations": citations,
    }]

    proposed_plan = state["proposed_plan"]
    if choice.tool == "optimiser" and result["feasible"]:
        best = result["best"]
        proposed_plan = {
            "product": best["product"], "retailer": best["retailer"],
            "discount_depth": best["discount_depth"], "weeks": best["weeks"],
            "display": best["display"], "result": best,
        }

    entry = trace_entry(
        "analyst", "run_tool", state["plan_version"], tool=choice.tool, arguments=choice.arguments,
        result_summary=choice.reason,
    )
    return {
        "tasks": tasks, "evidence": evidence, "proposed_plan": proposed_plan,
        "trace": state["trace"] + [entry],
    }


# ---------- planner_step: conflict_ / relax_ tasks ----------


def planner_step(state):
    task = next_actionable_task(state["tasks"])
    if task["id"].startswith("conflict_"):
        return _handle_conflict(state, task)
    if task["id"].startswith("relax_"):
        return _handle_relax(state, task)
    if task["id"].startswith("ask_"):
        return _handle_ask(state, task)
    if task["id"].startswith("replan_"):
        return _handle_replan(state, task)
    raise ValueError(f"planner_step cannot handle task {task['id']!r}")


def _handle_ask(state, task):
    missing = task.get("payload", {}).get("missing_fields", [])
    answers = interrupt({"type": "missing_info", "missing_fields": missing, "task_id": task["id"]})
    constraints = dict(state["constraints"])
    constraints.update(answers)
    tasks = _mark(state["tasks"], task["id"], "done")
    entry = trace_entry("user", "answer_missing", state["plan_version"], reason=f"user supplied {list(answers)} mid-run")
    return {"constraints": constraints, "tasks": tasks, "trace": state["trace"] + [entry]}


def _handle_replan(state, task):
    """PLAN_FAULT: rebuild the task skeleton from the goal and current
    constraints, keeping every task already done or dropped and adding
    only the ids that skeleton introduces that are not already present."""
    old_tasks = _mark(state["tasks"], task["id"], "done")
    existing_ids = {t["id"] for t in old_tasks}
    fresh = planner.build_task_graph(state["constraints"])
    new_tasks = old_tasks + [t for t in fresh if t["id"] not in existing_ids]
    plan_version = state["plan_version"] + 1
    entry = trace_entry(
        "planner", "rebuild_task_graph", plan_version,
        reason=task.get("payload", {}).get("reason", "rebuilding after an unclassified error"),
        diff=diff_tasks(old_tasks, new_tasks),
    )
    return {"tasks": new_tasks, "plan_version": plan_version, "trace": state["trace"] + [entry]}


def _handle_conflict(state, task):
    payload = task.get("payload", {})
    sources = payload.get("sources", [])
    decision = interrupt({"type": "conflict", "sources": sources, "task_id": task["id"]})
    tasks = _mark(state["tasks"], task["id"], "done")
    origin = payload.get("origin_task_id")
    if origin:
        # the original evidence-gathering task failed on the conflict;
        # the user's resolution stands in for it, so its dependents
        # (e.g. t3_optimise) are unblocked without redoing that lookup.
        tasks = _mark(tasks, origin, "dropped")
    entry = trace_entry("user", "resolve_conflict", state["plan_version"], reason=f"user resolved conflict: {decision}")
    return {
        "tasks": tasks, "trace": state["trace"] + [entry],
        "approvals": state["approvals"] + [{"conflict_resolution": decision}],
    }


def _handle_relax(state, task):
    report = task.get("payload", {})
    decision = interrupt({"type": "infeasible", "report": report, "task_id": task["id"]})
    tasks = _mark(state["tasks"], task["id"], "done")

    if decision.get("decision") == "accept_relaxation":
        constraints = dict(state["constraints"])
        relax = report.get("smallest_relaxation") or {}
        if relax:
            constraints[relax["field"]] = relax["new_value"]
        new_tasks = planner.apply_edit(tasks, ["t3_optimise"])
        plan_version = state["plan_version"] + 1
        entry = trace_entry(
            "user", "accept_relaxation", plan_version, reason=f"accepted relaxation: {relax}",
            diff=diff_tasks(tasks, new_tasks),
        )
        return {
            "constraints": constraints, "tasks": new_tasks, "plan_version": plan_version,
            "trace": state["trace"] + [entry],
        }

    entry = trace_entry("user", "decline_relaxation", state["plan_version"], reason="user declined the offered relaxation; no feasible plan")
    return {"tasks": tasks, "done": True, "trace": state["trace"] + [entry]}


def _mark(tasks, task_id, status):
    new_tasks = [dict(t) for t in tasks]
    for t in new_tasks:
        if t["id"] == task_id:
            t["status"] = status
    return new_tasks


# ---------- critic ----------


def critic_step(state):
    plan = state["proposed_plan"]
    verdict = critic.review(plan, state["constraints"]["budget_aed"])

    if verdict["approved"]:
        tasks = _mark(state["tasks"], "t4_review", "done")
        entry = trace_entry("critic", "approve", state["plan_version"], reason=verdict["reason"])
        return {
            "tasks": tasks, "trace": state["trace"] + [entry],
            "approvals": state["approvals"] + [{"critic": "approve"}],
        }

    rejections = state["rejections"] + 1
    messages = state["messages"] + [{"sender": "critic", "recipient": "analyst", "text": verdict["reason"]}]
    reject_entry = trace_entry("critic", "reject", state["plan_version"], reason=verdict["reason"])

    if rejections >= critic.MAX_REJECTIONS:
        tasks = _mark(state["tasks"], "t4_review", "failed")
        escalate_task = {
            "id": "escalate_1", "description": "escalate repeated critic rejections",
            "owner": "planner", "depends_on": [], "status": "pending", "payload": {"reason": verdict["reason"]},
        }
        new_tasks = tasks + [escalate_task]
        plan_version = state["plan_version"] + 1
        plan_entry = trace_entry(
            "planner", "escalate", plan_version, reason=f"{rejections} critic rejections; escalating",
            diff=diff_tasks(state["tasks"], new_tasks),
        )
        return {
            "tasks": new_tasks, "rejections": rejections, "messages": messages, "plan_version": plan_version,
            "trace": state["trace"] + [reject_entry, plan_entry],
        }

    tasks = [dict(t) for t in state["tasks"]]
    for t in tasks:
        if t["id"] in ("t3_optimise", "t4_review"):
            t["status"] = "pending"
    plan_version = state["plan_version"] + 1
    plan_entry = trace_entry(
        "planner", "revise", plan_version, reason="critic rejected; redoing the optimise step",
        diff=diff_tasks(state["tasks"], tasks),
    )
    return {
        "tasks": tasks, "rejections": rejections, "messages": messages, "proposed_plan": None,
        "plan_version": plan_version, "trace": state["trace"] + [reject_entry, plan_entry],
    }


def escalate_node(state):
    task = next_actionable_task(state["tasks"])
    decision = interrupt({
        "type": "escalate", "plan": state["proposed_plan"], "rejections": state["rejections"],
        "reason": task["payload"]["reason"],
    })
    tasks = _mark(state["tasks"], task["id"], "done")
    kind = decision.get("decision")

    if kind == "abandon":
        entry = trace_entry("user", "abandon", state["plan_version"], reason="user abandoned after repeated critic rejections")
        return {"tasks": tasks, "done": True, "trace": state["trace"] + [entry]}

    if kind == "override_approve":
        tasks = _mark(tasks, "t4_review", "done")
        entry = trace_entry("user", "override_approve", state["plan_version"], reason="user overrode the critic's rejection")
        return {"tasks": tasks, "trace": state["trace"] + [entry]}

    if kind == "new_constraints":
        constraints = dict(state["constraints"])
        constraints.update(decision.get("constraints", {}))
        new_tasks = planner.apply_edit(tasks, ["t3_optimise"])
        plan_version = state["plan_version"] + 1
        entry = trace_entry(
            "user", "new_constraints", plan_version, reason="user supplied new constraints after escalation",
            diff=diff_tasks(tasks, new_tasks),
        )
        return {
            "constraints": constraints, "tasks": new_tasks, "rejections": 0, "proposed_plan": None,
            "plan_version": plan_version, "trace": state["trace"] + [entry],
        }

    raise ValueError(f"unknown escalate decision: {decision}")


# ---------- human approval (approve writes the files) ----------


def human_approval_node(state, faults):
    constraints = dict(state["constraints"])
    old_budget = constraints.get("budget_aed")
    new_budget = faults.cut_budget(old_budget)

    if new_budget != old_budget:
        constraints["budget_aed"] = new_budget
        cut_entry = trace_entry(
            "faults", "cut_budget", state["plan_version"], reason=f"budget cut from {old_budget} to {new_budget} AED mid-run",
        )
        plan = state["proposed_plan"]
        if plan and plan["result"]["promo_spend_aed"] > new_budget:
            new_tasks = planner.apply_edit(state["tasks"], ["t3_optimise"])
            plan_version = state["plan_version"] + 1
            plan_entry = trace_entry(
                "planner", "revise", plan_version, reason="budget cut makes the current plan infeasible; reoptimising",
                diff=diff_tasks(state["tasks"], new_tasks),
            )
            return {
                "constraints": constraints, "tasks": new_tasks, "plan_version": plan_version,
                "proposed_plan": None, "trace": state["trace"] + [cut_entry, plan_entry],
            }
        return _ask_approval(state, constraints, [cut_entry])

    return _ask_approval(state, constraints, [])


def _ask_approval(state, constraints, extra_trace):
    decision = interrupt({"type": "approval", "plan": state["proposed_plan"]})
    kind = decision.get("decision")

    if kind == "approve":
        tasks = _mark(state["tasks"], "t5_finalize", "done")
        plan = dict(state["proposed_plan"])
        plan["start_date"] = date.fromisoformat(constraints["start_date"])
        out_dir = state["out_dir"]
        os.makedirs(out_dir, exist_ok=True)
        ics_path = write_ics(plan, os.path.join(out_dir, "promo.ics"), approved=True)
        docx_path = write_docx(plan, os.path.join(out_dir, "promo.docx"), approved=True)
        entry = trace_entry(
            "user", "approve", state["plan_version"], reason="plan approved",
            result_summary=f"wrote {ics_path}, {docx_path}",
        )
        return {
            "constraints": constraints, "tasks": tasks, "done": True,
            "approvals": state["approvals"] + [{"decision": "approve"}],
            "trace": state["trace"] + extra_trace + [entry],
        }

    if kind == "reject":
        entry = trace_entry("user", "reject", state["plan_version"], reason=decision.get("reason", "no reason given"))
        return {
            "constraints": constraints, "done": True,
            "approvals": state["approvals"] + [{"decision": "reject"}],
            "trace": state["trace"] + extra_trace + [entry],
        }

    if kind == "edit":
        edits = decision.get("edits", {})
        constraints.update(edits)
        affected = decision.get("affected_tasks", ["t3_optimise"])
        new_tasks = planner.apply_edit(state["tasks"], affected)
        plan_version = state["plan_version"] + 1
        entry = trace_entry(
            "user", "edit", plan_version, reason=f"edited {list(edits)}",
            diff=diff_tasks(state["tasks"], new_tasks),
        )
        return {
            "constraints": constraints, "tasks": new_tasks, "plan_version": plan_version, "proposed_plan": None,
            "approvals": state["approvals"] + [{"decision": "edit", "edits": edits}],
            "trace": state["trace"] + extra_trace + [entry],
        }

    raise ValueError(f"unknown approval decision: {decision}")


# ---------- wiring ----------


def build_graph(faults=None):
    """`faults` (a src.faults.FaultInjector) is bound here as a plain
    Python closure, not stored in AgentState: it is a live object with
    mutating internal flags (has this tool already crashed once?),
    which the checkpointer cannot serialize. Everything that actually
    needs to survive a resume -- which tool failed, what was cut --
    is written into the trace and other plain-data state fields
    instead."""
    faults = faults or FaultInjector()
    g = StateGraph(AgentState)
    g.add_node("extract", extract_node)
    g.add_node("ask_missing", ask_missing_node)
    g.add_node("build_graph", build_graph_node)
    g.add_node("analyst_step", lambda state: analyst_step(state, faults))
    g.add_node("planner_step", planner_step)
    g.add_node("critic_step", critic_step)
    g.add_node("escalate", escalate_node)
    g.add_node("human_approval", lambda state: human_approval_node(state, faults))

    g.set_entry_point("extract")
    g.add_conditional_edges("extract", route_after_extract, {"ask_missing": "ask_missing", "build_graph": "build_graph"})
    g.add_conditional_edges("ask_missing", route_after_extract, {"ask_missing": "ask_missing", "build_graph": "build_graph"})
    g.add_conditional_edges("build_graph", route, _ROUTE_MAP)
    g.add_conditional_edges("analyst_step", route, _ROUTE_MAP)
    g.add_conditional_edges("planner_step", route, _ROUTE_MAP)
    g.add_conditional_edges("critic_step", route, _ROUTE_MAP)
    g.add_conditional_edges("escalate", route, _ROUTE_MAP)
    g.add_conditional_edges("human_approval", route, _ROUTE_MAP)

    return g.compile(checkpointer=MemorySaver())
