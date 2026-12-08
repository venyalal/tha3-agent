"""The shared state that flows through the Planner/Analyst/Critic graph.

Everything is a plain dict so it can be checkpointed and written to a
JSONL trace without any custom serialisation code. A task is:

    {"id": str, "kind": str, "description": str, "why": str,
     "owner": "planner"|"analyst"|"critic", "depends_on": [task_id, ...],
     "status": "pending"|"done"|"failed"|"dropped"}

check_acyclic() is the one piece of code every new or edited task list
must pass before it is accepted; it is a plain depth-first search, no
LLM involved.
"""

from typing import Optional, TypedDict


class CyclicGraphError(Exception):
    pass


def check_acyclic(tasks):
    """Raise CyclicGraphError if depends_on edges form a cycle, or point
    at a task id that does not exist."""
    by_id = {t["id"]: t for t in tasks}
    status = {}  # id -> "visiting" | "done"

    def visit(tid, chain):
        if status.get(tid) == "done":
            return
        if status.get(tid) == "visiting":
            raise CyclicGraphError(f"cycle: {' -> '.join(chain + [tid])}")
        status[tid] = "visiting"
        for dep in by_id[tid]["depends_on"]:
            if dep not in by_id:
                raise CyclicGraphError(f"task {tid!r} depends on unknown task {dep!r}")
            visit(dep, chain + [tid])
        status[tid] = "done"

    for t in tasks:
        visit(t["id"], [])


def diff_tasks(old_tasks, new_tasks):
    """Describe what changed between two task lists: added ids, dropped
    ids, and ids whose status changed. Used for the trace's plan diff."""
    old_by_id = {t["id"]: t for t in old_tasks}
    new_by_id = {t["id"]: t for t in new_tasks}
    added = [tid for tid in new_by_id if tid not in old_by_id]
    dropped = [tid for tid in old_by_id if tid not in new_by_id]
    changed = [
        tid
        for tid in new_by_id
        if tid in old_by_id and old_by_id[tid]["status"] != new_by_id[tid]["status"]
    ]
    return {"added": added, "dropped": dropped, "status_changed": changed}


class AgentState(TypedDict, total=False):
    goal: str
    constraints: dict
    tasks: list
    plan_version: int
    evidence: list
    proposed_plan: Optional[dict]
    messages: list
    approvals: list
    trace: list
    rejections: int
    tool_failures: dict
    user_message: str
    done: bool
    out_dir: str
    trigger: str  # why the Planner must be consulted next ("" = it need not)
    pending: Optional[dict]  # a question waiting for the human
    rules: dict  # rule name -> {"value", "doc", "section"}
    settled: dict  # section title -> document the user chose
    review_ok: str  # the plan (as JSON) that passed review
    stop_reason: str
    overrides: dict  # constraints that replace the extracted ones (break-it reruns)


def new_state(user_message, out_dir="."):
    return {
        "user_message": user_message,
        "goal": "",
        "constraints": {},
        "tasks": [],
        "plan_version": 0,
        "evidence": [],
        "proposed_plan": None,
        "messages": [],
        "approvals": [],
        "trace": [],
        "rejections": 0,
        "tool_failures": {},
        "done": False,
        "out_dir": out_dir,
        "trigger": "",
        "pending": None,
        "rules": {},
        "settled": {},
        "review_ok": "",
        "stop_reason": "",
    }


def trace_entry(agent, action, plan_version, tool=None, arguments=None, result_summary=None, reason=None, diff=None):
    """One JSONL-ready trace row. Pure function (no state mutation) so
    every graph node can build its own trace addition and return
    state["trace"] + [entry] like any other field update."""
    import time

    return {
        "time": round(time.time(), 3),
        "agent": agent,
        "action": action,
        "tool": tool,
        "arguments": arguments,
        "result_summary": result_summary,
        "plan_version": plan_version,
        "diff": diff,
        "reason": reason,
    }
