"""Planner: turns a user message into a goal, constraints and a task
graph, then revises that graph every time a result or a diagnosis
comes back.

Two different kinds of decision live here, deliberately kept apart:
  - extract() is an LLM call (tag "planner.extract"): free text in,
    structured goal/constraints/missing_fields out.
  - build_task_graph() and revise() are plain code: given constraints
    or a Diagnosis, they decide what tasks exist next. No LLM call
    reorders or drops a task -- that is a runtime decision made from
    the diagnosis category, not from asking a model what to do.

Every new or edited task list is passed through
src.state.check_acyclic() before it replaces the old one; a graph that
fails that check is discarded and the previous (valid) list is kept.
"""

from src import diagnose, llm, state
from src.schemas import PlannerExtraction

REQUIRED_FIELDS = ["budget_aed", "products", "start_date"]


def extract(user_message):
    """One LLM call: parse the user's message into goal/constraints.
    Returns a PlannerExtraction. missing_fields lists any of
    REQUIRED_FIELDS the model could not find in the message."""
    prompt = f"Extract the promo-planning goal and constraints from this message:\n{user_message}"
    return llm.call(prompt, PlannerExtraction, tag="planner.extract")


def missing_from_constraints(constraints):
    """Which of budget/products/start_date are absent from a constraints
    dict. Pure code; used both right after extract() and again after
    every answer the user gives, until nothing is missing."""
    missing = []
    if not constraints.get("budget_aed"):
        missing.append("budget_aed")
    if not constraints.get("products"):
        missing.append("products")
    if not constraints.get("start_date"):
        missing.append("start_date")
    return missing


def missing_required(extraction):
    constraints = {
        "budget_aed": extraction.budget_aed,
        "products": extraction.products,
        "start_date": extraction.start_date,
    }
    missing = missing_from_constraints(constraints)
    for field in extraction.missing_fields:
        if field not in missing:
            missing.append(field)
    return missing


def build_task_graph(constraints):
    """The initial task skeleton: gather rules and past evidence, then
    optimise, then have the Critic review, then finalize. This shape
    is a fixed template -- the dynamic part is what revise() does to
    it afterwards, in response to results and diagnoses."""
    tasks = [
        {"id": "t1_rules", "description": "retrieve discount and margin rules", "owner": "analyst", "depends_on": [], "status": "pending"},
        {"id": "t2_history", "description": "retrieve past promo results", "owner": "analyst", "depends_on": [], "status": "pending"},
        {"id": "t3_optimise", "description": "find the best feasible promo", "owner": "analyst", "depends_on": ["t1_rules", "t2_history"], "status": "pending"},
        {"id": "t4_review", "description": "critic review of the proposed plan", "owner": "critic", "depends_on": ["t3_optimise"], "status": "pending"},
        {"id": "t5_finalize", "description": "human approval and export", "owner": "planner", "depends_on": ["t4_review"], "status": "pending"},
    ]
    state.check_acyclic(tasks)
    return tasks


def _next_id(tasks, prefix):
    n = sum(1 for t in tasks if t["id"].startswith(prefix))
    return f"{prefix}{n + 1}"


def revise(tasks, diagnosis):
    """Pure-code reaction to a Diagnosis: add, drop or reorder tasks.
    Returns a new task list; raises CyclicGraphError (propagated) only
    if the *caller* then tries to commit a bad list -- revise() itself
    only ever builds well-formed additions, so callers that want the
    "reject cyclic graphs" behaviour should check_acyclic() the result
    before accepting it (src.graph does this)."""
    new_tasks = [dict(t) for t in tasks]
    payload = dict(diagnosis.detail)

    if diagnosis.category == diagnose.MISSING_INFO:
        new_tasks.append({
            "id": _next_id(new_tasks, "ask_"), "description": "ask the user for missing input",
            "owner": "planner", "depends_on": [], "status": "pending", "payload": payload,
        })
    elif diagnosis.category == diagnose.CONFLICT:
        new_tasks.append({
            "id": _next_id(new_tasks, "conflict_"), "description": "show conflicting sources and ask the user",
            "owner": "planner", "depends_on": [], "status": "pending", "payload": payload,
        })
    elif diagnosis.category == diagnose.TOOL_FAULT:
        action = diagnosis.detail.get("action", "retry")
        new_tasks.append({
            "id": _next_id(new_tasks, f"{action}_"), "description": f"{action} {diagnosis.detail.get('tool')}",
            "owner": "analyst", "depends_on": [], "status": "pending", "payload": payload,
        })
    elif diagnosis.category == diagnose.INFEASIBLE:
        new_tasks.append({
            "id": _next_id(new_tasks, "relax_"), "description": "offer the smallest constraint relaxation",
            "owner": "planner", "depends_on": [], "status": "pending", "payload": payload,
        })
    elif diagnosis.category == diagnose.PLAN_FAULT:
        new_tasks.append({
            "id": _next_id(new_tasks, "replan_"), "description": "rebuild the task graph from the goal",
            "owner": "planner", "depends_on": [], "status": "pending", "payload": payload,
        })

    return new_tasks


def apply_edit(tasks, edited_task_ids):
    """A user edit touches one or more constraints; only the tasks that
    depend (directly or transitively) on the edited task ids need to
    rerun. Everything else keeps its "done" status and evidence."""
    by_id = {t["id"]: t for t in tasks}
    affected = set(edited_task_ids)
    changed = True
    while changed:
        changed = False
        for t in tasks:
            if t["id"] in affected:
                continue
            if any(dep in affected for dep in t["depends_on"]):
                affected.add(t["id"])
                changed = True

    new_tasks = []
    for t in tasks:
        t = dict(t)
        if t["id"] in affected and t["status"] in ("done", "failed"):
            t["status"] = "pending"
        new_tasks.append(t)
    return new_tasks
