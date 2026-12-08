import os
import uuid

import pytest
from langgraph.types import Command

from src import llm
from src.faults import FaultInjector
from src.graph import build_graph
from src.state import new_state
from src.tools.optimiser import optimise as run_optimiser

PRODUCT = "Cocoa Dune Milk Classic 100g"
USER_MESSAGE = "Plan a promo for Cocoa Dune Milk Classic 100g, budget 4000 AED, starting 2026-03-01."

EXTRACTION = {
    "goal": "plan a promo for Cocoa Dune Milk Classic 100g",
    "products": [PRODUCT],
    "retailers": ["Sahara Mart", "Oasis Grocer"],
    "budget_aed": 4000,
    "margin_floor_pct": 25.0,
    "start_date": "2026-03-01",
    "missing_fields": [],
}

RULES_CHOICE = {
    "tool": "rag", "arguments": {"question": "What is the maximum discount depth allowed?"},
    "reason": "check the discount ceiling",
}
HISTORY_CHOICE = {
    "tool": "rag", "arguments": {"question": "What were past promo results?"},
    "reason": "check past performance",
}


def optimise_choice(budget_aed=4000, retailers=("Sahara Mart", "Oasis Grocer"), margin_floor_pct=25.0):
    return {
        "tool": "optimiser",
        "arguments": {
            "products": [PRODUCT], "retailers": list(retailers),
            "budget_aed": budget_aed, "margin_floor_pct": margin_floor_pct,
        },
        "reason": "search for the best feasible promo",
    }


def make_app(scripts, max_calls=25, faults=None):
    llm.configure(llm.MockBackend(scripts), max_calls=max_calls)
    return build_graph(faults=faults)


def drive(app, state, answers):
    """Run to completion, resuming each interrupt with the next scripted
    answer. Returns the final state dict."""
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    result = app.invoke(state, config=config)
    for answer in answers:
        assert "__interrupt__" in result, "ran out of interrupts before the scripted answers did"
        result = app.invoke(Command(resume=answer), config=config)
    return result


def by_id(tasks):
    return {t["id"]: t for t in tasks}


# ---------- normal run / approval gate ----------


def test_normal_run_writes_files_after_approval(tmp_path):
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice()],
    })
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    result = drive(app, state, [{"decision": "approve"}])

    assert result["done"] is True
    assert result["proposed_plan"] is not None
    assert os.path.exists(os.path.join(tmp_path, "promo.ics"))
    assert os.path.exists(os.path.join(tmp_path, "promo.docx"))
    assert result["plan_version"] >= 1


def test_no_document_without_approval(tmp_path):
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice()],
    })
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    result = drive(app, state, [{"decision": "reject", "reason": "not interested"}])

    assert result["done"] is True
    assert not os.path.exists(os.path.join(tmp_path, "promo.ics"))
    assert not os.path.exists(os.path.join(tmp_path, "promo.docx"))


# ---------- missing info ----------


def test_missing_info_is_asked_mid_graph_and_resumed(tmp_path):
    extraction = dict(EXTRACTION, budget_aed=None, missing_fields=["budget_aed"])
    app = make_app({
        "planner.extract": [extraction],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice()],
    })
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    result = app.invoke(state, config=config)
    interrupt = result["__interrupt__"][0].value
    assert interrupt["type"] == "missing_info"
    assert interrupt["missing_fields"] == ["budget_aed"]

    result = app.invoke(Command(resume={"budget_aed": 4000}), config=config)
    result = app.invoke(Command(resume={"decision": "approve"}), config=config)
    assert result["done"] is True
    assert result["constraints"]["budget_aed"] == 4000


# ---------- each injectable fault ----------


def test_fault_cut_budget_reoptimises_once_mid_run(tmp_path):
    faults = FaultInjector(fault="cut_budget", new_budget_aed=2000.0)
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice(4000), optimise_choice(2000)],
    }, faults=faults)
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    result = drive(app, state, [{"decision": "approve"}])

    assert result["done"] is True
    assert result["constraints"]["budget_aed"] == 2000.0
    assert result["plan_version"] == 2
    cut_entries = [e for e in result["trace"] if e["tool"] is None and e["agent"] == "faults"]
    assert cut_entries and "cut from 4000" in cut_entries[0]["reason"]
    reopt_entries = [e for e in result["trace"] if "reoptimising" in (e["reason"] or "")]
    assert reopt_entries and reopt_entries[0]["plan_version"] == 2


def test_fault_crash_tool_once_retries_then_succeeds(tmp_path):
    faults = FaultInjector(fault="crash_tool_once", crash_tool="rag")
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, RULES_CHOICE, HISTORY_CHOICE, optimise_choice()],
    }, faults=faults)
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    result = drive(app, state, [{"decision": "approve"}])

    assert result["done"] is True
    assert by_id(result["tasks"])["t1_rules"]["status"] == "done"
    assert result["tool_failures"]["rag"] == 1


def test_fault_crash_tool_always_falls_back_by_dropping_the_task(tmp_path):
    faults = FaultInjector(fault="crash_tool_always", crash_tool="rag")
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, RULES_CHOICE, HISTORY_CHOICE, optimise_choice()],
    }, faults=faults)
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    result = drive(app, state, [{"decision": "approve"}])

    assert result["done"] is True
    # the fault crashes every "rag" call, not just t1's: by the time t2
    # also tries rag, tool_failures["rag"] is already nonzero, so t2 is
    # dropped on its very first (also failing) attempt, with no retry.
    assert by_id(result["tasks"])["t1_rules"]["status"] == "dropped"
    assert by_id(result["tasks"])["t2_history"]["status"] == "dropped"
    assert result["tool_failures"]["rag"] == 3
    fallback_entries = [e for e in result["trace"] if "falling back" in (e["reason"] or "")]
    assert len(fallback_entries) == 2


def test_fault_add_conflicting_doc_asks_the_user(tmp_path):
    faults = FaultInjector(fault="add_conflicting_doc")
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice()],
    }, faults=faults)
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    result = app.invoke(state, config=config)
    interrupt = result["__interrupt__"][0].value
    assert interrupt["type"] == "conflict"
    values = {s["value_pct"] for s in interrupt["sources"]}
    assert values == {60.0, 80.0}

    result = app.invoke(
        Command(resume={"decision": "keep_primary_policy_document"}), config=config,
    )
    assert by_id(result["tasks"])["t1_rules"]["status"] == "dropped"

    result = app.invoke(Command(resume={"decision": "approve"}), config=config)
    assert result["done"] is True


def test_fault_drop_retailer_removes_it_from_the_search(tmp_path):
    faults = FaultInjector(fault="drop_retailer", drop="Qwikstop")
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [
            RULES_CHOICE, HISTORY_CHOICE,
            optimise_choice(retailers=("Sahara Mart", "Oasis Grocer", "Qwikstop")),
        ],
    }, faults=faults)
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    result = drive(app, state, [{"decision": "approve"}])

    assert result["done"] is True
    assert result["proposed_plan"]["retailer"] != "Qwikstop"


# ---------- critic rejection, escalation and override ----------


def test_critic_rejection_escalates_after_three_then_user_overrides(tmp_path):
    wrong = optimise_choice(budget_aed=4000)  # the real constraint is cut to 2000 below
    app = make_app({
        "planner.extract": [dict(EXTRACTION, budget_aed=2000)],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, wrong, wrong, wrong],
    })
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    result = app.invoke(state, config=config)
    interrupt = result["__interrupt__"][0].value
    assert interrupt["type"] == "escalate"
    assert interrupt["rejections"] == 3
    assert "budget" in interrupt["reason"]

    reject_entries = [e for e in result["trace"] if e["action"] == "reject"]
    assert len(reject_entries) == 3

    result = app.invoke(Command(resume={"decision": "override_approve"}), config=config)
    assert "__interrupt__" in result and result["__interrupt__"][0].value["type"] == "approval"
    result = app.invoke(Command(resume={"decision": "approve"}), config=config)

    assert result["done"] is True
    assert os.path.exists(os.path.join(tmp_path, "promo.ics"))


# ---------- user edit ----------


def test_user_edit_replans_only_the_affected_tasks(tmp_path):
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice(4000), optimise_choice(2000)],
    })
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    result = app.invoke(state, config=config)
    assert result["__interrupt__"][0].value["type"] == "approval"
    v1_evidence_count = len(result["evidence"])

    result = app.invoke(
        Command(resume={"decision": "edit", "edits": {"budget_aed": 2000}, "affected_tasks": ["t3_optimise"]}),
        config=config,
    )
    assert "__interrupt__" in result
    result = app.invoke(Command(resume={"decision": "approve"}), config=config)

    assert result["done"] is True
    assert result["constraints"]["budget_aed"] == 2000
    assert result["plan_version"] == 2
    # t1/t2 evidence was kept, not redone, after the edit
    assert by_id(result["tasks"])["t1_rules"]["status"] == "done"
    edit_entries = [e for e in result["trace"] if e["action"] == "edit"]
    # t5_finalize was already "pending" (never reached "done") so it is not
    # among the tasks whose *status* changes, even though it is reopened.
    assert edit_entries and edit_entries[0]["diff"]["status_changed"] == ["t3_optimise", "t4_review"]
    assert len(result["evidence"]) > v1_evidence_count


# ---------- infeasible goal ----------


def test_infeasible_goal_offers_relaxation_and_recovers(tmp_path):
    # the smallest relaxation is a number computed by the optimiser over the
    # real data, not invented here: recompute it so the scripted second
    # optimiser call uses the same budget the graph will actually relax to.
    report = run_optimiser(
        products=[PRODUCT], retailers=["Sahara Mart", "Oasis Grocer"], budget_aed=50, margin_floor_pct=25.0,
    )
    relaxed_budget = report["smallest_relaxation"]["new_value"]

    app = make_app({
        "planner.extract": [dict(EXTRACTION, budget_aed=50)],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice(50), optimise_choice(relaxed_budget)],
    })
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    result = app.invoke(state, config=config)
    interrupt = result["__interrupt__"][0].value
    assert interrupt["type"] == "infeasible"
    assert interrupt["report"]["binding_constraint"] == "budget_aed"
    assert interrupt["report"]["smallest_relaxation"]["new_value"] == relaxed_budget

    result = app.invoke(Command(resume={"decision": "accept_relaxation"}), config=config)
    assert result["__interrupt__"][0].value["type"] == "approval"
    result = app.invoke(Command(resume={"decision": "approve"}), config=config)

    assert result["done"] is True
    assert os.path.exists(os.path.join(tmp_path, "promo.ics"))


def test_infeasible_goal_declined_ends_with_no_plan(tmp_path):
    app = make_app({
        "planner.extract": [dict(EXTRACTION, budget_aed=50)],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice(50)],
    })
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    result = drive(app, state, [{"decision": "decline"}])

    assert result["done"] is True
    assert result["proposed_plan"] is None
    assert not os.path.exists(os.path.join(tmp_path, "promo.ics"))


# ---------- call cap ----------


def test_call_cap_stops_the_run_cleanly(tmp_path):
    app = make_app({
        "planner.extract": [EXTRACTION],
        "analyst.choose": [RULES_CHOICE, HISTORY_CHOICE, optimise_choice()],
    }, max_calls=1)
    state = new_state(USER_MESSAGE, out_dir=str(tmp_path))
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    with pytest.raises(llm.CallCapExceeded):
        app.invoke(state, config=config)

    checkpointed = app.get_state(config).values
    assert checkpointed["goal"]
    assert by_id(checkpointed["tasks"])["t1_rules"]["status"] == "pending"
