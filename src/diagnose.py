"""Classify a failure, by plain code -- no LLM is involved anywhere in
this file, per the project rule that failure diagnosis is a code check.

diagnose() looks at the exception and a small context dict and returns
one of five categories:

  TOOL_FAULT    a tool call itself broke (crashed, timed out, raised).
                Caller retries once, then falls back.
  PLAN_FAULT    the task graph itself is broken (a cycle, an unknown
                dependency, a malformed LLM reply). Caller replans.
  MISSING_INFO  the Planner does not have enough input yet (budget,
                dates or products). Caller asks the user.
  CONFLICT      two retrieved sources disagree on a rule. Caller shows
                both and asks the user.
  INFEASIBLE    the optimiser found no plan that clears every
                constraint. Caller offers the smallest relaxation.
"""

from src.tools.database import QueryNotAllowed
from src.tools.documents import ApprovalRequired
from src.tools.simulator import InvalidSimulatorInput

TOOL_FAULT = "TOOL_FAULT"
PLAN_FAULT = "PLAN_FAULT"
MISSING_INFO = "MISSING_INFO"
CONFLICT = "CONFLICT"
INFEASIBLE = "INFEASIBLE"

_TOOL_EXCEPTIONS = (QueryNotAllowed, InvalidSimulatorInput, ApprovalRequired, RuntimeError, ConnectionError, TimeoutError)


class Diagnosis:
    def __init__(self, category, reason, detail=None):
        self.category = category
        self.reason = reason
        self.detail = detail or {}

    def to_dict(self):
        return {"category": self.category, "reason": self.reason, "detail": self.detail}


def diagnose(error, context=None):
    """`context` may carry, in priority order:
    missing_fields, conflicting_sources, infeasible_report, cyclic
    (checked before the exception type, since those are not really
    about `error` at all but about the state the caller is in)."""
    context = context or {}

    if context.get("missing_fields"):
        return Diagnosis(
            MISSING_INFO,
            "the plan is missing required input: " + ", ".join(context["missing_fields"]),
            {"missing_fields": context["missing_fields"]},
        )
    if context.get("conflicting_sources"):
        return Diagnosis(
            CONFLICT,
            "retrieved sources disagree on a rule",
            {"sources": context["conflicting_sources"], "origin_task_id": context.get("origin_task_id")},
        )
    if context.get("infeasible_report"):
        return Diagnosis(
            INFEASIBLE,
            "no plan satisfies every constraint: " + context["infeasible_report"].get("binding_constraint", "unknown"),
            context["infeasible_report"],
        )
    if context.get("bad_arguments"):
        return Diagnosis(PLAN_FAULT, f"bad tool call: {error}", {})
    if context.get("cyclic"):
        return Diagnosis(PLAN_FAULT, "the proposed task graph contains a cycle", {})

    if isinstance(error, _TOOL_EXCEPTIONS):
        tool = context.get("tool", "unknown")
        prior_failures = context.get("tool_failures", {}).get(tool, 0)
        if prior_failures == 0:
            return Diagnosis(TOOL_FAULT, f"{tool} failed ({error}); will retry", {"tool": tool, "action": "retry"})
        return Diagnosis(TOOL_FAULT, f"{tool} failed again ({error}); falling back", {"tool": tool, "action": "fallback"})

    return Diagnosis(PLAN_FAULT, f"unclassified error: {error}", {})
