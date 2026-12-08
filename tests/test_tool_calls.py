import pytest

from src import analyst
from src.faults import FaultInjector
from src.tool_calls import BadToolOutput, MalformedToolCall, check_call, check_output
from tests.test_graph import Model, Run

PROMO = {"product": "p", "retailer": "r", "discount_depth": 0.2, "weeks": 2, "display": False}


@pytest.mark.parametrize("tool, args", [
    ("shell", {}),
    ("database", {}),
    ("database", {"sql": 5}),
    ("rag", {}),
    ("simulator", {"promos": [dict(PROMO, weeks="2")]}),
    ("compare", {"promos": "all"}),
    ("optimiser", {"budget": 10}),
    ("need_info", {"question": ["a"]}),
    ("documents", {"promos": [{}]}),
])
def test_malformed_calls_are_refused(tool, args):
    with pytest.raises(MalformedToolCall):
        check_call(tool, args)


def test_good_call_passes_and_bad_output_is_refused():
    check_call("simulator", {"promos": [PROMO], "propose": True})
    for tool in ("simulator", "optimiser", "rag", "database", "documents"):
        with pytest.raises(BadToolOutput):
            check_output(tool, 42)


def test_malformed_call_is_never_executed(monkeypatch):
    ran = []
    monkeypatch.setattr(analyst, "_execute", lambda *a: ran.append(a))
    with pytest.raises(MalformedToolCall):
        analyst.run_tool("database", {"query": "SELECT 1"}, {}, {}, FaultInjector())
    assert not ran


def test_malformed_call_is_diagnosed_in_the_loop(tmp_path):
    bad = {"tool": "rag", "arguments": {"text": "rules"}, "reason": "look up"}
    run = Run(tmp_path, Model(analyst_choose=[bad]))
    assert any("PLAN_FAULT: bad tool call: rag" in e["reason"] for e in run.trace("diagnose"))
