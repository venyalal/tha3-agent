import pytest

from src import llm, planner
from src.run import tasks_for
from src.schemas import PlannerExtraction


def test_extract_parses_a_scripted_reply():
    llm.configure(llm.MockBackend({"planner.extract": [{"goal": "plan a promo", "budget_aed": 2000}]}))
    extraction = planner.extract("promo, budget 2000 AED")
    assert isinstance(extraction, PlannerExtraction)
    assert extraction.budget_aed == 2000


def test_missing_fields_are_listed():
    assert planner.missing_from_constraints({}) == ["budget_aed", "products", "start_date"]


def test_check_tasks_keeps_finished_work_and_reruns_reused_ids():
    done = [dict(t, status="done") for t in tasks_for(["retrieve", "optimise"])]
    new = tasks_for(["retrieve", "optimise", "review"])[1:]
    tasks = planner.check_tasks(new, done)
    assert [(t["kind"], t["status"]) for t in tasks] == [
        ("retrieve", "done"), ("optimise", "pending"), ("review", "pending")]


@pytest.mark.parametrize("change", [
    {"depends_on": ["t1_review"]},  # cycle
    {"depends_on": ["ghost"]},
    {"owner": "critic"},
])
def test_check_tasks_rejects_bad_lists(change):
    tasks = tasks_for(["retrieve", "review"])
    tasks[0].update(change)
    with pytest.raises(planner.InvalidPlan):
        planner.check_tasks(tasks, [])


def test_model_is_told_the_error_once():
    prompts = []

    class Backend(llm.MockBackend):
        def generate(self, prompt, tag):
            prompts.append(prompt)
            return super().generate(prompt, tag)

    bad = tasks_for(["retrieve"])
    bad[0]["depends_on"] = ["ghost"]
    reply = {"decision": "add", "reason": "x", "tasks": bad}
    good = dict(reply, tasks=tasks_for(["retrieve"]))
    llm.configure(Backend({"planner.plan": [reply, good]}))
    _, tasks = planner.decide({"trigger": "start"}, [])
    assert len(tasks) == 1 and "unknown task" in prompts[1]
