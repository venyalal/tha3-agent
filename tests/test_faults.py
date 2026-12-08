import pytest

from src.faults import FaultInjector


def test_no_fault_is_a_no_op():
    f = FaultInjector(fault=None)
    assert f.cut_budget(1000) == 1000
    f.maybe_crash("simulator")  # must not raise
    assert f.rag_extra_folder() is None
    assert f.filter_retailers(["A", "B"]) == ["A", "B"]


def test_cut_budget_lowers_but_never_raises():
    f = FaultInjector(fault="cut_budget", new_budget_aed=50.0)
    assert f.cut_budget(1000) == 50.0
    assert f.cut_budget(10) == 10  # never raises the budget back up


def test_cut_budget_fires_only_once():
    f = FaultInjector(fault="cut_budget", new_budget_aed=50.0)
    assert f.cut_budget(1000) == 50.0
    assert f.cut_budget(1000) == 1000  # second visit to the node: no second cut


def test_crash_tool_once_then_clean():
    f = FaultInjector(fault="crash_tool_once", crash_tool="simulator")
    with pytest.raises(RuntimeError):
        f.maybe_crash("simulator")
    f.maybe_crash("simulator")  # second call is clean


def test_crash_tool_always_keeps_crashing():
    f = FaultInjector(fault="crash_tool_always", crash_tool="simulator")
    with pytest.raises(RuntimeError):
        f.maybe_crash("simulator")
    with pytest.raises(RuntimeError):
        f.maybe_crash("simulator")


def test_crash_only_hits_the_named_tool():
    f = FaultInjector(fault="crash_tool_always", crash_tool="simulator")
    f.maybe_crash("database")  # must not raise, wrong tool


def test_add_conflicting_doc_returns_conflict_folder():
    f = FaultInjector(fault="add_conflicting_doc")
    assert f.rag_extra_folder() is not None
    assert f.rag_extra_folder().endswith("docs_kb_conflict")


def test_drop_retailer_removes_named_retailer():
    f = FaultInjector(fault="drop_retailer", drop="Qwikstop")
    assert f.filter_retailers(["Sahara Mart", "Qwikstop"]) == ["Sahara Mart"]
