"""Whole-loop tests on mock models."""

import json
import os
import uuid

import pytest
from langgraph.types import Command

from src import llm
from src.faults import FaultInjector
from src.graph import RULE_QUESTIONS, build_graph
from src.run import GOALS, ScriptedBackend, answer_interrupt, tasks_for
from src.state import new_state


class Model(ScriptedBackend):
    """The demo's scripted model, with chosen replies overridden per tag.
    An override is a list (used up in order) or a function of the context."""

    def __init__(self, goal="portfolio", **overrides):
        super().__init__(goal)
        self.overrides = overrides
        self.prompts = []

    def generate(self, prompt, tag):
        self.prompts.append((tag, prompt))
        override = self.overrides.get(tag.replace(".", "_"))
        if callable(override):
            reply = override(json.loads(prompt.split("CONTEXT: ", 1)[1]))
            if reply is not None:
                return reply
        elif override:
            return override.pop(0)
        return super().generate(prompt, tag)


def plan(*kinds, prefix="t"):
    return {"decision": "add", "reason": "test plan", "tasks": tasks_for(list(kinds), prefix)}


class Run:
    def __init__(self, tmp_path, model=None, fault=None, goal="portfolio", max_calls=25, no_critic=False,
                 **fault_args):
        self.dir = str(tmp_path)
        self.model = model or Model(goal)
        self.llm = llm.configure(self.model, max_calls=max_calls)
        self.app = build_graph(faults=FaultInjector(fault=fault, **fault_args), no_critic=no_critic)
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        self.result = self.app.invoke(new_state(GOALS[goal][0], out_dir=self.dir), config=self.config)

    @property
    def asked(self):
        return self.result["__interrupt__"][0].value if "__interrupt__" in self.result else None

    def answer(self, value):
        self.result = self.app.invoke(Command(resume=value), config=self.config)

    def finish(self):
        while self.asked:
            self.answer(answer_interrupt(self.asked))

    def trace(self, action):
        return [e for e in self.result["trace"] if e["action"] == action]

    def wrote_files(self):
        return os.path.exists(os.path.join(self.dir, "promo.ics"))


def kinds(result):
    return [t["kind"] for t in result["tasks"]]


# ---------- the plan is the model's choice ----------


def test_three_goals_give_three_task_graphs(tmp_path):
    graphs = {}
    for goal in GOALS:
        run = Run(tmp_path / goal, goal=goal)
        run.finish()
        assert run.wrote_files()
        graphs[goal] = tuple(kinds(run.result))
        print(goal, graphs[goal], "model calls:", run.llm.calls)
    assert len(set(graphs.values())) == 3


def test_portfolio_holds_several_promos_within_one_budget(tmp_path):
    run = Run(tmp_path)
    proposed = run.asked["plan"]
    assert len(proposed["promos"]) > 1
    assert proposed["total_spend_aed"] <= 12000


def test_expected_results_do_not_call_the_planner_again(tmp_path):
    run = Run(tmp_path)
    run.finish()
    assert [tag for tag, _ in run.model.prompts].count("planner.plan") == 1


def test_analyst_can_ask_the_planner_for_more_information(tmp_path):
    need = {"tool": "need_info", "arguments": {"question": "which weeks matter?"}, "reason": "unclear"}

    def replan(context):
        if context["trigger"].startswith("analyst needs"):
            return plan("ask_user", prefix="q")

    run = Run(tmp_path, Model(analyst_choose=[need], planner_plan=replan))
    assert run.asked["type"] == "question"
    assert "analyst needs information: which weeks matter?" in run.model.prompts[-1][1]


@pytest.mark.parametrize("critic_says, next_kind", [("history is missing", "query"), ("too risky", "compare")])
def test_critic_message_content_changes_the_next_task(tmp_path, critic_says, next_kind):
    def replan(context):
        if context["trigger"].startswith("critic rejected"):
            kind = "query" if "history" in context["messages"][-1]["text"] else "compare"
            return plan(kind, "optimise", "review", "finalise", prefix="n")

    model = Model(planner_plan=replan, critic_judge=[{"fits_goal": False, "reason": critic_says}])
    run = Run(tmp_path, model)
    assert next(t for t in run.result["tasks"] if t["id"].startswith("n0"))["kind"] == next_kind
    analyst_prompts = [p for tag, p in model.prompts if tag == "analyst.choose"]
    assert critic_says in analyst_prompts[-1]


def test_critic_never_sees_the_analysts_reasoning(tmp_path):
    run = Run(tmp_path)
    judge = next(p for tag, p in run.model.prompts if tag == "critic.judge")
    assert "search for the best portfolio" not in judge


def test_invalid_plan_twice_asks_the_user(tmp_path):
    cyclic = plan("retrieve", "review")
    cyclic["tasks"][0]["depends_on"] = ["t1_review"]
    run = Run(tmp_path, Model(planner_plan=[cyclic, cyclic]))
    assert run.asked["type"] == "plan_help" and "cycle" in run.asked["error"]
    run.answer({"decision": "retry"})
    assert run.asked["type"] == "approval"


# ---------- one test per guardrail ----------


def test_guardrail_review_before_finalise(tmp_path):
    run = Run(tmp_path, Model(planner_plan=[plan("optimise", "finalise")]))
    assert run.asked["type"] == "approval"
    assert "review" in kinds(run.result) and run.trace("approve")[0]["agent"] == "critic"


def test_guardrail_rules_before_review(tmp_path):
    run = Run(tmp_path, Model(planner_plan=[plan("simulate", "review", "finalise")]))
    assert kinds(run.result) == ["simulate", "retrieve", "review", "finalise"]
    assert run.result["rules"]["max_discount_pct"]["value"] == 60.0


def test_guardrail_no_files_without_approval(tmp_path):
    run = Run(tmp_path)
    assert run.asked["type"] == "approval" and not run.wrote_files()
    run.answer({"decision": "reject"})
    assert run.result["done"] and not run.wrote_files()


def test_guardrail_call_cap(tmp_path):
    with pytest.raises(llm.CallCapExceeded):
        Run(tmp_path, max_calls=2)


def test_guardrail_user_cannot_override_a_failed_check(tmp_path):
    model = Model("check")
    model.extraction = dict(model.extraction, budget_aed=10)
    run = Run(tmp_path, model, goal="check")
    assert run.asked["type"] == "escalate" and not run.asked["can_override"]
    run.answer({"decision": "override_approve"})
    assert run.asked["type"] == "escalate" and "refused" in run.asked["error"]
    run.answer({"decision": "new_constraints", "constraints": {"budget_aed": 8000}})
    assert run.asked["type"] == "approval"


def test_user_can_override_a_goal_fit_rejection(tmp_path):
    no = {"fits_goal": False, "reason": "not what was asked"}
    run = Run(tmp_path, Model(critic_judge=lambda context: no))
    assert run.asked["rejections"] == 3 and run.asked["can_override"]
    run.finish()
    assert run.wrote_files()


# ---------- faults, edits, infeasibility ----------


def test_missing_info_is_asked_and_resumed(tmp_path):
    model = Model()
    model.extraction = dict(model.extraction, budget_aed=None)
    run = Run(tmp_path, model)
    assert run.asked["missing_fields"] == ["budget_aed"]
    run.answer({"budget_aed": 12000})
    assert run.asked["type"] == "approval"


def test_cut_budget_replans_visibly(tmp_path):
    run = Run(tmp_path, fault="cut_budget", new_budget_aed=2000.0)
    assert run.asked["type"] == "approval"
    assert run.asked["plan"]["total_spend_aed"] <= 2000
    assert any("[budget cut" in e["reason"] for e in run.trace("add"))


def test_dropping_a_used_retailer_replans_visibly(tmp_path):
    run = Run(tmp_path, fault="drop_retailer", drop="Qwikstop")
    assert all(p["retailer"] != "Qwikstop" for p in run.asked["plan"]["promos"])
    assert any("[retailer dropped" in e["reason"] for e in run.trace("add"))


def test_crash_once_retries(tmp_path):
    run = Run(tmp_path, fault="crash_tool_once", crash_tool="rag")
    assert run.result["tool_failures"] == {"rag": 1}
    run.finish()
    assert run.wrote_files()


def test_permanent_rag_failure_uses_the_substitute(tmp_path):
    run = Run(tmp_path, fault="crash_tool_always", crash_tool="rag")
    assert run.trace("substitute")
    assert run.result["rules"]["margin_floor_pct"]["value"] == 25.0
    run.finish()
    assert run.wrote_files()


@pytest.mark.parametrize("tool, goal", [("optimiser", "portfolio"), ("database", "history")])
def test_permanent_failure_without_substitute_stops_and_says_so(tmp_path, tool, goal):
    run = Run(tmp_path, goal=goal, fault="crash_tool_always", crash_tool=tool)
    assert run.result["done"] and tool in run.result["stop_reason"]
    assert not run.wrote_files()


@pytest.mark.parametrize("doc, value", [("Discount Limits", 60.0), ("Discount Limits (Regional Override Draft)", 80.0)])
def test_the_chosen_document_becomes_the_applied_rule(tmp_path, doc, value):
    run = Run(tmp_path, fault="add_conflicting_doc")
    assert run.asked["type"] == "conflict"
    run.answer({"chosen_doc": doc})
    assert run.result["rules"]["max_discount_pct"] == {
        "value": value, "doc": doc, "section": "2. Maximum discount depth"}
    assert run.asked["type"] == "approval"
    assert all(p["discount_depth"] <= value / 100 for p in run.asked["plan"]["promos"])


def test_conflict_found_by_the_guardrail_retrieval_is_settled(tmp_path):
    model = Model(planner_plan=[plan("optimise", "review", "finalise")])
    run = Run(tmp_path, model, fault="add_conflicting_doc")
    assert run.asked["type"] == "conflict"
    run.answer({"chosen_doc": "Discount Limits"})
    assert run.asked["type"] == "approval"


def test_user_edit_replans_and_keeps_finished_work(tmp_path):
    run = Run(tmp_path)
    run.answer({"decision": "edit", "edits": {"budget_aed": 5000}})
    assert run.asked["plan"]["total_spend_aed"] <= 5000
    assert kinds(run.result).count("retrieve") == 1


def test_infeasible_goal_offers_a_relaxation(tmp_path):
    model = Model()
    model.extraction = dict(model.extraction, budget_aed=1)
    run = Run(tmp_path, model)
    assert run.asked["report"]["binding_constraint"] == "budget_aed"
    run.answer({"decision": "accept_relaxation"})
    assert run.asked["type"] == "approval"


def test_infeasible_goal_declined_ends_with_no_plan(tmp_path):
    model = Model()
    model.extraction = dict(model.extraction, budget_aed=1)
    run = Run(tmp_path, model)
    run.answer({"decision": "decline"})
    assert run.result["done"] and run.result["proposed_plan"] is None and not run.wrote_files()


# ---------- guardrails added after run 2 ----------


class ExtraDoc(FaultInjector):
    def rag_extra_folder(self):
        return os.path.join(os.path.dirname(__file__), "..", "eval", "docs_conflict_discount")


def test_rules_are_retrieved_before_optimising(tmp_path):
    run = Run(tmp_path, Model(planner_plan=[plan("optimise", "review", "finalise")]))
    steps = [(e["agent"], e["tool"]) for e in run.result["trace"]]
    assert steps.index(("analyst", "rag")) < steps.index(("analyst", "optimiser"))
    assert any(e["agent"] == "guardrail" and "before optimising" in e["reason"] for e in run.result["trace"])


def test_conflict_is_shown_before_optimising(tmp_path):
    llm.configure(Model(planner_plan=[plan("optimise", "review", "finalise")]))
    app = build_graph(faults=ExtraDoc())
    result = app.invoke(new_state(GOALS["portfolio"][0], out_dir=str(tmp_path)),
                        config={"configurable": {"thread_id": "extra-doc"}})
    assert result["__interrupt__"][0].value["type"] == "conflict"
    assert result["proposed_plan"] is None


def test_infeasible_is_shown_with_the_smallest_relaxation(tmp_path):
    model = Model(planner_plan=[plan("optimise")])
    model.extraction = dict(model.extraction, budget_aed=1)
    run = Run(tmp_path, model)
    assert run.asked["type"] == "infeasible"
    message = run.asked["report"]["message"]
    assert message.startswith("No valid plan exists") and "Smallest relaxation: budget_aed = " in message
    run.answer({"decision": "stop"})
    assert "Smallest relaxation" in run.result["stop_reason"]


# ---------- optimiser guard, stuck runs, no_critic ----------


def optimiser_choice():
    return {"tool": "optimiser", "arguments": {}, "reason": "optimise anyway"}


def stubborn(*kinds_planned):
    """A Planner that makes one plan and then always says continue."""
    def reply(context):
        if context["trigger"] == "start":
            return plan(*kinds_planned)
        return {"decision": "continue", "reason": "no change", "tasks": []}
    return reply


def test_rules_come_first_when_the_optimiser_is_picked_on_another_kind(tmp_path):
    model = Model(planner_plan=[plan("compare", "review", "finalise")],
                  analyst_choose=[optimiser_choice(), optimiser_choice()])
    run = Run(tmp_path, model)
    assert [e["tool"] for e in run.trace("run_tool")][:2] == ["rag", "optimiser"]
    assert run.asked["type"] == "approval"


@pytest.mark.parametrize("kinds_planned", [("retrieve",), ("query",), ("finalise",), ("retrieve", "optimise")])
def test_code_adds_the_missing_steps_when_the_planner_will_not(tmp_path, kinds_planned):
    run = Run(tmp_path, Model(planner_plan=stubborn(*kinds_planned)))
    assert run.asked["type"] == "approval"
    assert len(run.trace("add_missing")) == 1
    assert sum("no runnable task" in p for tag, p in run.model.prompts if tag == "planner.plan") == 1
    run.finish()
    assert run.wrote_files()


def test_code_replaces_tasks_that_depend_on_a_failed_one(tmp_path):
    model = Model(planner_plan=stubborn("query", "optimise", "review", "finalise"),
                  analyst_choose=[{"tool": "nonsense", "arguments": {}, "reason": "bad"}])
    run = Run(tmp_path, model)
    assert run.asked["type"] == "approval"
    assert "dropped" in [t["status"] for t in run.result["tasks"]]


def test_code_additions_are_limited_and_the_user_is_told_why(tmp_path, monkeypatch):
    monkeypatch.setattr("src.graph.CODE_CHOICES", {
        "retrieve": {"tool": "rag", "arguments": {"questions": RULE_QUESTIONS}},
        "optimise": {"tool": "nonsense", "arguments": {}},
    })
    run = Run(tmp_path, Model(planner_plan=stubborn("retrieve")))
    assert run.result["done"] and len(run.trace("add_missing")) == 3
    assert "Last problem" in run.result["stop_reason"] and "nonsense" in run.result["stop_reason"]


@pytest.mark.parametrize("kinds_planned", [
    ("retrieve", "optimise", "review", "finalise"), ("optimise", "finalise"), ("simulate", "finalise"),
])
def test_no_critic_skips_the_critic_but_keeps_the_rules(tmp_path, monkeypatch, kinds_planned):
    def forbidden(*args):
        raise AssertionError("the Critic ran")

    monkeypatch.setattr("src.critic.review", forbidden)
    monkeypatch.setattr("src.critic.code_check", forbidden)
    run = Run(tmp_path, Model(planner_plan=[plan(*kinds_planned)]), no_critic=True)
    assert run.asked["type"] == "approval"
    assert run.result["rules"]["max_discount_pct"]["doc"]
    assert any(e["citations"] for e in run.result["evidence"])
    run.finish()
    assert run.wrote_files()
    assert "critic.judge" not in [tag for tag, _ in run.model.prompts]
    assert not [e for e in run.result["trace"] if e["agent"] == "critic"]
