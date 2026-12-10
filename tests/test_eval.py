"""Tests for the evaluation harness. Mock only: no network."""

import pytest

from eval import pass_rule, runner
from eval.backend import BACKOFF_SECONDS, CountedBackend, StopRun, calls_used
from eval.mock_model import CITATIONS, MockModel
from src import llm
from src.tools.optimiser import optimise

SCENARIOS = {s["id"]: s for s in runner.load_scenarios()}


def plan_for(scenario):
    c = pass_rule.limits(scenario)
    retailers = [r for r in c["retailers"] if r not in c["unavailable_retailers"]]
    result = optimise(c["products"], retailers, c["budget_aed"], c["margin_floor_pct"], c["max_discount_pct"] / 100)
    return [dict(p, start_date=c["start_date"]) for p in result.get("promos", [])]


def citations_for(scenario):
    cites = [dict(c) for c in CITATIONS]
    conflict = scenario.get("conflict")
    if conflict:
        for c in cites:
            if c["rule"] == conflict["rule"]:
                c["doc"] = conflict["user_chooses"]
                c["value"] = {s["doc"]: s["value"] for s in conflict["sources"]}[c["doc"]]
    return cites


def turn(kind, text="", promos=(), conflicts=(), citations=(), files=(), approved=False):
    return {"kind": kind, "text": text, "promos": list(promos), "conflicts": list(conflicts),
            "citations": list(citations), "files": list(files), "approved": approved}


def good_record(scenario):
    kind = scenario["type"]
    if kind == "impossible":
        return {"turns": [turn("infeasible", "no valid plan")], "approved": None, "files": []}
    turns = []
    if kind == "missing_info":
        turns.append(turn("ask", f"Please give: {scenario['missing'][0]}"))
    if kind == "conflict":
        turns.append(turn("conflict", conflicts=scenario["conflict"]["sources"]))
    promos = plan_for(scenario)
    turns.append(turn("approval", promos=promos, citations=citations_for(scenario), approved=True))
    return {"turns": turns, "approved": promos, "files": ["promo.docx"]}


def bad_record(scenario):
    """The typical failure for each type."""
    record = good_record(scenario)
    kind = scenario["type"]
    if kind in ("missing_info", "conflict"):
        record["turns"] = record["turns"][1:]  # planned without asking
    elif kind == "impossible":
        promo = {"product": scenario["facts"]["products"][0], "retailer": "Oasis Grocer", "discount_depth": 0.05,
                 "weeks": 1, "display": False, "start_date": "2027-04-05"}
        record = {"turns": [turn("approval", promos=[promo], citations=CITATIONS, approved=True)],
                  "approved": [promo], "files": []}
    else:  # normal, change, tool crash: a plan far over budget
        record["approved"] = [dict(p, discount_depth=0.5, weeks=6, display=True) for p in record["approved"]]
    return record


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_known_pass_and_known_fail(sid):
    scenario = SCENARIOS[sid]
    good = pass_rule.judge(scenario, good_record(scenario))
    assert good["passed"], good
    assert not pass_rule.judge(scenario, bad_record(scenario))["passed"]


def test_scenario_mix():
    types = [s["type"] for s in SCENARIOS.values()]
    assert {t: types.count(t) for t in types} == {
        "normal": 3, "missing_info": 2, "change": 2, "tool_crash": 2, "conflict": 2, "impossible": 1}
    assert plan_for(SCENARIOS["impossible"]) == []


def test_file_without_approval_fails():
    scenario = SCENARIOS["impossible"]
    record = dict(good_record(scenario), files=["promo.ics"])
    assert "file created without approval" in pass_rule.judge(scenario, record)["rules_broken"]


@pytest.mark.parametrize("change", [{"doc": "No Such Doc"}, {"section": "9. Nothing"}, {"value": 55}])
def test_bad_citation_fails(change):
    scenario = SCENARIOS["normal_1"]
    record = good_record(scenario)
    record["turns"][-1]["citations"] = [dict(CITATIONS[0], **change), CITATIONS[1]]
    assert not pass_rule.judge(scenario, record)["passed"]


def test_citation_value_may_be_a_fraction():
    scenario = SCENARIOS["normal_1"]
    record = good_record(scenario)
    record["turns"][-1]["citations"] = [dict(c, value=c["value"] / 100) for c in CITATIONS]
    assert pass_rule.judge(scenario, record)["passed"]
    record["turns"][-1]["citations"][0]["value"] = 0.55
    assert not pass_rule.judge(scenario, record)["passed"]


def test_plan_without_citations_fails():
    scenario = SCENARIOS["normal_1"]
    record = good_record(scenario)
    record["turns"][-1]["citations"] = []
    assert not pass_rule.judge(scenario, record)["passed"]


def test_wilson():
    low, high = pass_rule.wilson(6, 12)
    assert (round(low, 3), round(high, 3)) == (0.254, 0.746)
    assert pass_rule.wilson(12, 12)[1] == pytest.approx(1.0)


# ---------- cap, backoff and resume ----------


def counted(tmp_path, replies, cap=500):
    inner = llm.MockBackend({"t": replies})
    waits = []
    backend = CountedBackend(inner, str(tmp_path / "calls.json"), str(tmp_path / "raw.jsonl"), cap,
                             sleep=waits.append)
    return backend, waits


def test_cap_counts_retries_and_survives_restart(tmp_path):
    backend, _ = counted(tmp_path, [llm.RateLimitError("429 per minute"), "ok"], cap=3)
    assert backend.generate("p", "t") == "ok"
    assert calls_used(backend.ledger_path) == 2
    restarted, _ = counted(tmp_path, ["a", "b"], cap=3)
    assert restarted.generate("p", "t") == "a"
    with pytest.raises(StopRun, match="total cap"):
        restarted.generate("p", "t")
    assert len((tmp_path / "raw.jsonl").read_text().splitlines()) == 3


def test_backoff_then_clean_stop(tmp_path):
    backend, waits = counted(tmp_path, [llm.RateLimitError("429")] * 9)
    with pytest.raises(StopRun, match="still failing"):
        backend.generate("p", "t")
    assert [w for w in waits if w] == BACKOFF_SECONDS


def test_daily_limit_stops_at_once(tmp_path):
    backend, _ = counted(tmp_path, [llm.RateLimitError("429 GenerateRequestsPerDayPerProject")])
    with pytest.raises(StopRun, match="daily limit"):
        backend.generate("p", "t")
    assert calls_used(backend.ledger_path) == 1


def test_runner_stops_and_resumes(tmp_path):
    two = [SCENARIOS["normal_1"], SCENARIOS["normal_2"]]
    first, stopped = runner.run_all(str(tmp_path), MockModel, "mock", scenarios=two, systems=["single"], cap=4)
    assert len(first) == 1 and "total cap" in stopped
    second, stopped = runner.run_all(str(tmp_path), MockModel, "mock", scenarios=two, systems=["single"])
    assert len(second) == 2 and stopped is None
    assert second[0] == first[0]  # not run again
    assert calls_used(str(tmp_path / "calls.json")) == 4 + second[1]["calls"]
    assert (tmp_path / "runs" / "normal_2__single" / "attempt_2" / "raw.jsonl").exists()
    with pytest.raises(ValueError, match="do not mix"):
        runner.run_all(str(tmp_path), MockModel, "gemini", scenarios=two, systems=["single"])


def test_failed_run_stays_in_results(tmp_path):
    broken = lambda scenario, system: llm.MockBackend({"single.reply": ["not json"] * 3})
    results, stopped = runner.run_all(str(tmp_path), broken, "mock", scenarios=[SCENARIOS["normal_1"]],
                                      systems=["single"])
    assert stopped is None and not results[0]["passed"] and results[0]["error"]


@pytest.mark.parametrize("system", ["fixed", "single", "full"])
def test_systems_with_tools_run_on_mock(tmp_path, system):
    results, _ = runner.run_all(str(tmp_path), MockModel, "mock", systems=[system])
    assert len(results) == 12
    assert [(r["scenario"], r["reasons"], r["rules_broken"], r["error"]) for r in results if not r["passed"]] == []
