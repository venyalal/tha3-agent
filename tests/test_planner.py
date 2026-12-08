from src import diagnose, llm, planner
from src.schemas import PlannerExtraction
from src.state import CyclicGraphError, check_acyclic


def test_extract_parses_a_scripted_reply():
    backend = llm.MockBackend({
        "planner.extract": [{
            "goal": "plan a promo for Milk Classic",
            "products": ["Cocoa Dune Milk Classic 100g"],
            "retailers": ["Sahara Mart"],
            "budget_aed": 2000,
            "margin_floor_pct": 25.0,
            "start_date": "2026-03-01",
            "missing_fields": [],
        }],
    })
    llm.configure(backend, max_calls=25)
    extraction = planner.extract("promo Milk Classic at Sahara Mart, budget 2000 AED")
    assert isinstance(extraction, PlannerExtraction)
    assert extraction.budget_aed == 2000


def test_missing_required_flags_absent_fields():
    extraction = PlannerExtraction(goal="plan something", missing_fields=[])
    missing = planner.missing_required(extraction)
    assert "budget_aed" in missing
    assert "products" in missing
    assert "start_date" in missing


def test_missing_required_empty_when_all_present():
    extraction = PlannerExtraction(
        goal="plan", products=["X"], budget_aed=1000, start_date="2026-01-01", missing_fields=[],
    )
    assert planner.missing_required(extraction) == []


def test_build_task_graph_is_acyclic():
    tasks = planner.build_task_graph({})
    check_acyclic(tasks)  # should not raise
    ids = {t["id"] for t in tasks}
    assert "t3_optimise" in ids and "t4_review" in ids


def test_revise_adds_ask_task_on_missing_info():
    tasks = planner.build_task_graph({})
    d = diagnose.diagnose(ValueError("x"), {"missing_fields": ["budget_aed"]})
    new_tasks = planner.revise(tasks, d)
    check_acyclic(new_tasks)
    assert len(new_tasks) == len(tasks) + 1
    assert new_tasks[-1]["owner"] == "planner"
    assert new_tasks[-1]["id"].startswith("ask_")


def test_revise_adds_relax_task_on_infeasible():
    tasks = planner.build_task_graph({})
    report = {"binding_constraint": "budget_aed", "smallest_relaxation": {"field": "budget_aed", "new_value": 500}}
    d = diagnose.diagnose(RuntimeError("x"), {"infeasible_report": report})
    new_tasks = planner.revise(tasks, d)
    assert new_tasks[-1]["id"].startswith("relax_")


def test_revise_adds_retry_then_fallback_task_on_tool_fault():
    tasks = planner.build_task_graph({})
    d1 = diagnose.diagnose(RuntimeError("boom"), {"tool": "simulator", "tool_failures": {}})
    after_first = planner.revise(tasks, d1)
    assert after_first[-1]["id"].startswith("retry_")

    d2 = diagnose.diagnose(RuntimeError("boom"), {"tool": "simulator", "tool_failures": {"simulator": 1}})
    after_second = planner.revise(after_first, d2)
    assert after_second[-1]["id"].startswith("fallback_")


def test_apply_edit_only_reopens_affected_downstream_tasks():
    tasks = planner.build_task_graph({})
    for t in tasks:
        t["status"] = "done"
    edited = planner.apply_edit(tasks, ["t3_optimise"])
    by_id = {t["id"]: t for t in edited}
    assert by_id["t1_rules"]["status"] == "done"       # not downstream of t3, untouched
    assert by_id["t3_optimise"]["status"] == "pending"  # the edited task itself
    assert by_id["t4_review"]["status"] == "pending"   # depends on t3, reopened
    assert by_id["t5_finalize"]["status"] == "pending"  # transitively depends on t3
