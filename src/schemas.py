"""Pydantic schemas for every structured LLM reply in the agent loop.

Each schema names exactly what a backend (mock or Gemini) must return
for one kind of call. src.llm.call() validates every reply against one
of these before anyone downstream touches it; a reply that does not
match raises LLMError, which src.diagnose treats as a tool fault.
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


class PlannerTaskEdit(BaseModel):
    """A single extra task the Planner wants to add after seeing a result."""

    id: str
    description: str
    owner: Literal["planner", "analyst", "critic"]
    depends_on: list[str] = []


class AnalystChoice(BaseModel):
    """Which tool the Analyst picks for one task, and its arguments."""

    tool: Literal["database", "rag", "simulator", "optimiser"]
    arguments: dict
    reason: str
