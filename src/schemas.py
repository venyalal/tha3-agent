"""Pydantic schemas for every structured LLM reply in the agent loop.

Each schema names exactly what a backend (mock or Gemini) must return
for one kind of call. src.llm.call() validates every reply against one
of these before anyone downstream touches it; a reply that does not
match raises LLMError.
"""

from typing import Literal, Optional

from pydantic import BaseModel


class PlannerExtraction(BaseModel):
    """What the Planner pulls out of the user's first message."""

    goal: str
    products: list[str] = []
    retailers: list[str] = []
    budget_aed: Optional[float] = None
    margin_floor_pct: Optional[float] = None
    start_date: Optional[str] = None  # ISO date, e.g. "2026-03-01"
    missing_fields: list[str] = []


class TaskSpec(BaseModel):
    """One task the Planner wants to run. The kinds are a fixed safe menu."""

    id: str
    kind: Literal["retrieve", "query", "simulate", "optimise", "compare", "ask_user", "review", "finalise"]
    description: str
    owner: Literal["planner", "analyst", "critic"]
    depends_on: list[str] = []
    why: str


class PlanReply(BaseModel):
    """The Planner's decision. `tasks` is the whole list still to be run."""

    decision: Literal["continue", "add", "drop", "reorder", "stop"]
    reason: str
    tasks: list[TaskSpec] = []


class AnalystChoice(BaseModel):
    """Which tool the Analyst picks for one task, and its arguments.
    "need_info" sends a request back to the Planner instead."""

    tool: Literal["database", "rag", "simulator", "optimiser", "compare", "holidays", "need_info"]
    arguments: dict = {}
    reason: str


class CriticJudgement(BaseModel):
    """The Critic's one model call: does the plan fit what the user asked?"""

    fits_goal: bool
    reason: str
