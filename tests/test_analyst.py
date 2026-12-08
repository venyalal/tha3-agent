import pytest

from src import analyst, llm
from src.faults import FaultInjector
from src.schemas import AnalystChoice


def test_choose_tool_parses_scripted_reply():
    backend = llm.MockBackend({
        "analyst.choose": [{
            "tool": "simulator",
            "arguments": {
                "product_name": "Cocoa Dune Milk Classic 100g", "retailer_name": "Sahara Mart",
                "discount_depth": 0.2, "weeks": 4, "display": True,
            },
            "reason": "check a mid-depth promo",
        }],
    })
    llm.configure(backend, max_calls=25)
    choice = analyst.choose_tool("simulate a promo", "plan a promo", {})
    assert isinstance(choice, AnalystChoice)
    assert choice.tool == "simulator"


def test_run_tool_database():
    choice = AnalystChoice(tool="database", arguments={"sql": "SELECT * FROM retailers"}, reason="look up retailers")
    result, citations = analyst.run_tool(choice, FaultInjector())
    assert len(result) == 3
    assert citations == []


def test_run_tool_rag_returns_citations():
    choice = AnalystChoice(tool="rag", arguments={"question": "What is the gross margin floor?"}, reason="check margin rule")
    result, citations = analyst.run_tool(choice, FaultInjector())
    assert result != "not found"
    assert citations and "doc" in citations[0] and "section" in citations[0]


def test_run_tool_simulator():
    choice = AnalystChoice(
        tool="simulator",
        arguments={
            "product_name": "Cocoa Dune Milk Classic 100g", "retailer_name": "Sahara Mart",
            "discount_depth": 0.2, "weeks": 4, "display": True,
        },
        reason="check a promo",
    )
    result, citations = analyst.run_tool(choice, FaultInjector())
    assert "incremental_profit_aed" in result
    assert citations == []


def test_run_tool_optimiser_with_drop_retailer_fault():
    choice = AnalystChoice(
        tool="optimiser",
        arguments={
            "products": ["Cocoa Dune Milk Classic 100g"],
            "retailers": ["Sahara Mart", "Qwikstop"],
            "budget_aed": 5000, "margin_floor_pct": 25.0,
        },
        reason="find the best promo",
    )
    result, _ = analyst.run_tool(choice, FaultInjector(fault="drop_retailer", drop="Qwikstop"))
    assert result["feasible"] is True
    assert result["best"]["retailer"] != "Qwikstop"


def test_run_tool_raises_on_crash_fault():
    choice = AnalystChoice(
        tool="simulator",
        arguments={
            "product_name": "Cocoa Dune Milk Classic 100g", "retailer_name": "Sahara Mart",
            "discount_depth": 0.2, "weeks": 4, "display": True,
        },
        reason="check a promo",
    )
    with pytest.raises(RuntimeError):
        analyst.run_tool(choice, FaultInjector(fault="crash_tool_always", crash_tool="simulator"))


def test_conflicting_sources_detects_disagreeing_percentages():
    hits = [
        {"doc": "Discount Limits", "section": "2. Maximum discount depth", "text": "No promo may exceed 60%."},
        {"doc": "Discount Limits (Override)", "section": "2. Maximum discount depth", "text": "Promos may run up to 80%."},
    ]
    conflicts = analyst.conflicting_sources(hits)
    assert len(conflicts) == 2
    assert {c["value_pct"] for c in conflicts} == {60.0, 80.0}


def test_conflicting_sources_empty_when_hits_agree():
    hits = [
        {"doc": "A", "section": "1", "text": "limit is 60%."},
        {"doc": "B", "section": "1", "text": "limit is 60% as well."},
    ]
    assert analyst.conflicting_sources(hits) == []
