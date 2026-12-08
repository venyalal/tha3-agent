from src.diagnose import CONFLICT, INFEASIBLE, MISSING_INFO, PLAN_FAULT, TOOL_FAULT, diagnose
from src.tools.simulator import InvalidSimulatorInput


def test_missing_info_takes_priority():
    d = diagnose(InvalidSimulatorInput("x"), {"missing_fields": ["budget_aed"]})
    assert d.category == MISSING_INFO
    assert "budget_aed" in d.detail["missing_fields"]


def test_conflict_detected():
    sources = [{"doc": "a", "value_pct": 60}, {"doc": "b", "value_pct": 80}]
    d = diagnose(RuntimeError("x"), {"conflicting_sources": sources})
    assert d.category == CONFLICT
    assert d.detail["sources"] == sources


def test_infeasible_detected():
    report = {"binding_constraint": "budget_aed", "smallest_relaxation": {"field": "budget_aed", "new_value": 500}}
    d = diagnose(RuntimeError("x"), {"infeasible_report": report})
    assert d.category == INFEASIBLE
    assert d.detail["binding_constraint"] == "budget_aed"


def test_cyclic_graph_is_plan_fault():
    d = diagnose(RuntimeError("x"), {"cyclic": True})
    assert d.category == PLAN_FAULT


def test_tool_exception_first_failure_is_retry():
    d = diagnose(InvalidSimulatorInput("boom"), {"tool": "simulator", "tool_failures": {}})
    assert d.category == TOOL_FAULT
    assert d.detail["action"] == "retry"


def test_tool_exception_second_failure_is_fallback():
    d = diagnose(InvalidSimulatorInput("boom"), {"tool": "simulator", "tool_failures": {"simulator": 1}})
    assert d.category == TOOL_FAULT
    assert d.detail["action"] == "fallback"


def test_unclassified_error_is_plan_fault():
    d = diagnose(ValueError("mystery"), {})
    assert d.category == PLAN_FAULT
