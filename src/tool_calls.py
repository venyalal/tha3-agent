"""Pydantic checks on every tool call: the name and arguments before it
runs, the output after. A malformed call raises MalformedToolCall and is
never executed; a malformed output raises BadToolOutput, which is treated
like any other tool failure (retry, substitute, stop)."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, model_validator


class MalformedToolCall(ValueError):
    pass


class BadToolOutput(RuntimeError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class DatabaseArgs(Strict):
    sql: str


class SearchArgs(Strict):
    question: Optional[str] = None
    questions: Optional[list[str]] = None

    @model_validator(mode="after")
    def has_a_question(self):
        if not (self.question or self.questions):
            raise ValueError("give 'question' or 'questions'")
        return self


class Promo(Strict):
    product: str
    retailer: str
    discount_depth: float
    weeks: int
    display: bool
    start_date: Optional[str] = None


class SimulatorArgs(Strict):
    promos: list[Promo]
    propose: bool = False


class OptimiserArgs(Strict):
    products: Optional[list[str]] = None
    retailers: Optional[list[str]] = None
    budget_aed: Optional[float] = None
    margin_floor_pct: Optional[float] = None
    max_discount: Optional[float] = None


class NeedInfoArgs(Strict):
    question: Optional[str] = None


class HolidaysArgs(Strict):
    year: int


class FilePromo(BaseModel):
    product: str
    retailer: str
    discount_depth: float
    weeks: int
    display: bool
    start_date: str


class FileArgs(Strict):
    promos: list[FilePromo]


class Section(BaseModel):
    doc: str
    section: str
    text: str


class Simulated(BaseModel):
    product: str
    retailer: str
    discount_depth: float
    weeks: int
    display: bool
    promo_spend_aed: float
    gross_margin_pct: float
    incremental_profit_aed: float


class Optimised(BaseModel):
    feasible: bool
    promos: list[Simulated] = []


class Holiday(BaseModel):
    date: str
    name: str


class Holidays(BaseModel):
    year: int
    source: Literal["live", "cache"]
    holidays: list[Holiday]
    note: str


ARGUMENTS = {
    "holidays": HolidaysArgs,
    "database": DatabaseArgs, "rag": SearchArgs, "doc_reader": SearchArgs, "simulator": SimulatorArgs,
    "compare": SimulatorArgs, "optimiser": OptimiserArgs, "need_info": NeedInfoArgs, "documents": FileArgs,
}
OUTPUTS = {
    "holidays": Holidays,
    "database": list[dict], "rag": list[Section] | str, "doc_reader": list[Section] | str,
    "simulator": list[Simulated], "compare": list[Simulated], "optimiser": Optimised, "documents": list[str],
}


def check_call(tool, args):
    if tool not in ARGUMENTS:
        raise MalformedToolCall(f"unknown tool: {tool!r}")
    try:
        ARGUMENTS[tool].model_validate(args)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "arguments"
        raise MalformedToolCall(f"{tool}: {where}: {first['msg']}") from exc


def check_output(tool, output):
    try:
        TypeAdapter(OUTPUTS[tool]).validate_python(output)
    except ValidationError as exc:
        raise BadToolOutput(f"{tool} returned malformed output: {exc.errors()[0]['msg']}") from exc
