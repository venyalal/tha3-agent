"""Planner: reads the user's message, then decides with the model which
tasks to run, and changes that list when something unexpected happens.

Model-decided: which task kinds, how many, their order and
dependencies, and after a trigger whether to continue, add, drop,
reorder or stop.
Code-decided: the menu of kinds, which agent owns each kind, validation
of the list, and when the Planner is consulted at all.

The Planner is consulted (one model call, tag "planner.plan") only on
these triggers; the trigger string is put in the prompt:
  "start"                        first plan, no tasks yet
  "critic rejected: ..."         the Critic rejected the proposed plan
  "analyst needs information: ..."
  "unexpected result: ..."       retrieval found nothing, or a query was empty
  "bad tool call: ..."           unusable tool name, arguments or reply
  "tool fallback: ..."           a failed tool was replaced by a substitute
  "conflict settled: ..."        the user chose between two documents
  "relaxation accepted: ..."     the user relaxed an infeasible constraint
  "budget cut: ..."              the plan no longer fits the budget
  "retailer dropped: ..."        the plan used a retailer that is gone
  "user edit: ..."               the user changed the plan at approval
  "user answered: ..."           the answer to an ask_user task
  "new constraints: ..."         after an escalation
  "guardrail: ..."               finalise was reached with no proposed plan
  "no runnable task"             the list ran out without finalising
A task that returns what was expected does not call the Planner.

An invalid or cyclic list is sent back to the model once with the
error; if the second list is also invalid the user is asked.
"""

import json

from src import llm, state
from src.schemas import PlannerExtraction, PlanReply
from src.tools.database import SCHEMA

OWNERS = {
    "retrieve": "analyst", "query": "analyst", "simulate": "analyst", "optimise": "analyst",
    "compare": "analyst", "ask_user": "planner", "review": "critic", "finalise": "planner",
}
MAX_TASKS = 12

TOOLS = {
    "retrieve": "search the policy documents (discount ceiling, margin floor, retailer terms, past results)",
    "query": "run a SELECT on tables products, retailers, sales",
    "simulate": "simulate chosen promos; can propose them as the plan",
    "optimise": "search for the best portfolio of promos under the constraints and propose it",
    "compare": "simulate several options side by side without proposing one",
    "ask_user": "ask the user a question",
    "review": "the Critic checks the proposed plan",
    "finalise": "ask the user to approve the plan, then write the files",
}


class InvalidPlan(Exception):
    pass


def extract(user_message):
    """One model call: parse the user's message into goal/constraints."""
    prompt = (
        "Extract the promo-planning goal and constraints from this message. "
        f"Reply with JSON matching {json.dumps(PlannerExtraction.model_json_schema())}\n"
        f"Message: {user_message}"
    )
    return llm.call(prompt, PlannerExtraction, tag="planner.extract")


def missing_from_constraints(constraints):
    """Which of budget/products/start_date are absent. Pure code."""
    return [f for f in ("budget_aed", "products", "start_date") if not constraints.get(f)]


def check_tasks(new_tasks, done_tasks):
    """Return the full task list (finished tasks first, then the new
    ones as pending). A new task reusing a finished id means "run it
    again". Raises InvalidPlan."""
    ids = [t["id"] for t in new_tasks]
    if not ids:
        raise InvalidPlan("the task list is empty; use decision 'stop' to stop")
    if len(ids) != len(set(ids)):
        raise InvalidPlan("task ids must be unique")
    if len(ids) > MAX_TASKS:
        raise InvalidPlan(f"at most {MAX_TASKS} tasks")
    for t in new_tasks:
        if t["owner"] != OWNERS[t["kind"]]:
            raise InvalidPlan(f"task {t['id']}: kind {t['kind']} is owned by {OWNERS[t['kind']]}")
    tasks = [t for t in done_tasks if t["id"] not in ids]
    tasks += [dict(t, status="pending") for t in new_tasks]
    try:
        state.check_acyclic(tasks)
    except state.CyclicGraphError as exc:
        raise InvalidPlan(str(exc)) from exc
    return tasks


def decide(context, tasks):
    """Ask the model what to do next. Returns (PlanReply, new task list).
    Tries twice; the second prompt carries the first error."""
    done = [t for t in tasks if t["status"] in ("done", "dropped")]
    error = None
    for _ in range(2):
        prompt = (
            "You are the Planner of a promo-planning team. Decide which tasks to run next. "
            "Task kinds and tools are listed in the context. 'tasks' must hold every task still to run; "
            "finished tasks are kept for you, and reusing a finished id runs it again. "
            "Use decision 'continue' to leave the remaining list unchanged.\n"
            f"Each task's owner is fixed by its kind: {json.dumps(OWNERS)}\n"
            f"Database tables and columns: {SCHEMA}\n"
            f"Reply with JSON matching {json.dumps(PlanReply.model_json_schema())}\n"
            f"CONTEXT: {json.dumps(dict(context, tools=TOOLS, error_in_your_last_reply=error), default=str)}"
        )
        try:
            reply = llm.call(prompt, PlanReply, tag="planner.plan")
            if reply.decision == "stop" or (reply.decision == "continue" and tasks):
                return reply, tasks
            return reply, check_tasks([t.model_dump() for t in reply.tasks], done)
        except (InvalidPlan, llm.LLMError) as exc:
            error = str(exc)[:500]
    raise InvalidPlan(error)
