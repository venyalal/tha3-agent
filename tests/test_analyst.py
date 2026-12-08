import pytest

from src import analyst, llm
from src.faults import FaultInjector

PRODUCT = "Cocoa Dune Milk Classic 100g"
CONSTRAINTS = {
    "products": [PRODUCT], "retailers": ["Sahara Mart", "Qwikstop"], "budget_aed": 5000,
    "margin_floor_pct": 25.0, "start_date": "2026-03-01",
}
PROMO = {"product": PRODUCT, "retailer": "Sahara Mart", "discount_depth": 0.2, "weeks": 4, "display": True}


def run(tool, args, faults=None):
    return analyst.run_tool(tool, args, CONSTRAINTS, {}, faults or FaultInjector())


def test_choose_tool_parses_scripted_reply():
    llm.configure(llm.MockBackend({"analyst.choose": [{"tool": "need_info", "reason": "which weeks?"}]}))
    assert analyst.choose_tool({"task": "x"}).tool == "need_info"


def test_run_tool_database():
    result, citations = run("database", {"sql": "SELECT * FROM retailers"})
    assert len(result) == 3 and citations == []


@pytest.mark.parametrize("tool", ["rag", "doc_reader"])
def test_rag_and_its_substitute_find_the_margin_rule(tool):
    result, citations = run(tool, {"question": "What is the gross margin floor?"})
    assert any(h["section"] == "2. Floor definition" for h in result)
    assert citations and "doc" in citations[0]


def test_run_tool_simulator():
    result, _ = run("simulator", {"promos": [PROMO]})
    assert result[0]["start_date"] == "2026-03-01" and "incremental_profit_aed" in result[0]


def test_optimiser_arguments_can_only_be_tightened():
    args = {"budget_aed": 99999, "margin_floor_pct": 1, "max_discount": 0.3, "retailers": ["Oasis Grocer"]}
    bounded = analyst.bounded_args(args, dict(CONSTRAINTS, unavailable_retailers=["Qwikstop"]), {})
    assert bounded["budget_aed"] == 5000 and bounded["margin_floor_pct"] == 25.0
    assert bounded["max_discount"] == 0.3 and bounded["retailers"] == ["Sahara Mart"]


def test_run_tool_raises_on_crash_fault():
    with pytest.raises(RuntimeError):
        run("simulator", {"promos": [PROMO]}, FaultInjector(fault="crash_tool_always", crash_tool="simulator"))


def test_conflicting_sources_detects_disagreeing_percentages():
    hits = [
        {"doc": "Discount Limits", "section": "2. Maximum discount depth", "text": "No promo may exceed 60%."},
        {"doc": "Override", "section": "2. Maximum discount depth", "text": "Promos may run up to 80%."},
    ]
    assert {c["value_pct"] for c in analyst.conflicting_sources(hits)} == {60.0, 80.0}


def test_conflicting_sources_empty_when_hits_agree():
    hits = [{"doc": "A", "section": "1", "text": "limit is 60%."}, {"doc": "B", "section": "1", "text": "60% too."}]
    assert analyst.conflicting_sources(hits) == []
