"""The Streamlit screen. Left: chat. Centre: task graph and plan.
Right: agent trace. Sidebar: model switch and the break-it panel.
"""

import os
import subprocess
import sys

import streamlit as st

from src import view
from src.faults import (ADD_CONFLICTING_DOC, CRASH_TOOL_ALWAYS, CRASH_TOOL_ONCE, CUT_BUDGET,
                        DROP_RETAILER, FaultInjector)
from src.run import GOALS
from src.session import GEMINI, MOCK, Session, reply_from_text
from src.tools.database import DEFAULT_DB_PATH

BREAKS = {
    CUT_BUDGET: "Cut the budget",
    CRASH_TOOL_ONCE: "Crash a tool once",
    CRASH_TOOL_ALWAYS: "Crash it for good",
    ADD_CONFLICTING_DOC: "Add the conflicting document",
    DROP_RETAILER: "Drop a retailer",
}
EXAMPLES = {"portfolio": "Example: best promos", "check": "Example: check one promo",
            "history": "Example: use past sales"}


def say(who, text):
    st.session_state.chat.append((who, text))


def status_line(session):
    """What the assistant tells the user after a step."""
    if session.error:
        return session.error
    asked = session.asked
    if not asked:
        if session.approved:
            return "Approved. The calendar and document are ready to download."
        return f"The run ended. {session.state.get('stop_reason') or 'No files were written.'}"
    if asked["type"] == "missing_info":
        names = ", ".join(f.replace("_aed", "").replace("_", " ") for f in asked["missing_fields"])
        return f"I still need: {names}. Write dates like 2026-03-01."
    if asked["type"] == "question":
        return asked["question"]
    if asked["type"] == "approval":
        return "A plan is ready. Approve, edit or reject it."
    return "I need a decision from you. See the middle column."


def start(message, **options):
    try:
        session = Session(message, mode=st.session_state.get("mode", MOCK), **options)
    except Exception:
        say("assistant", "Gemini could not be started. Check the API key setup in the README, or switch to Mock.")
        return None
    st.session_state.session = session
    with st.spinner("Planning"):
        session.start(on_update=show_graph)
    say("assistant", status_line(session))
    return session


def resume(value):
    session = st.session_state.session
    with st.spinner("Planning"):
        session.answer(value, on_update=show_graph)
    say("assistant", status_line(session))
    st.rerun()


def show_graph(state):
    """Redraw the graph. Called after every step of a run."""
    if state.get("tasks"):
        with st.session_state.graph_slot.container():
            st.caption(f"Plan version {state['plan_version']}. Green is done, amber is next, "
                       "grey is waiting, red has failed.")
            st.graphviz_chart(view.task_graph(state["tasks"]))


def new_request(text):
    say("user", text)
    st.session_state.pop("broken", None)
    start(text)


def handle_chat(text):
    session = st.session_state.get("session")
    if session is None:
        return new_request(text)
    reply = reply_from_text(session, text)
    if reply is not None:
        say("user", text)
        return resume(reply)
    if not session.asked and not text.strip().endswith("?"):
        return new_request(text)
    say("user", text)
    say("assistant", view.answer_question(text, session.state))


def chat_column():
    st.subheader("Chat")
    for key, label in EXAMPLES.items():
        if st.button(label, key=f"example_{key}"):
            new_request(GOALS[key][0])
    text = st.chat_input("State a goal or ask a follow-up question")
    if text:
        handle_chat(text)
    for who, line in st.session_state.chat:
        with st.chat_message(who):
            st.text(line)


def conflict_box(asked, state):
    st.warning("Two documents disagree on a rule. Choose which one applies.")
    for number, source in enumerate(asked["sources"]):
        st.text(f"{source['doc']}, section {source['section']}: {source['value_pct']:g}%")
        if st.button(f"Use {source['doc']}", key=f"conflict_{number}"):
            resume({"chosen_doc": source["doc"]})


def infeasible_box(asked, state):
    report = asked["report"]
    st.warning(f"No plan meets every constraint. {report['reason']}")
    relax = report.get("smallest_relaxation")
    if relax and st.button(f"Change {relax['field']} to {relax['new_value']}"):
        resume({"decision": "accept_relaxation"})
    if st.button("Stop without a plan"):
        resume({"decision": "decline"})


def escalate_box(asked, state):
    st.warning(f"The Critic rejected the plan {asked['rejections']} times. {asked['reason']}")
    budget = st.number_input("New budget (AED)", min_value=0.0, value=float(state["constraints"]["budget_aed"]))
    if st.button("Try this budget"):
        resume({"decision": "new_constraints", "constraints": {"budget_aed": budget}})
    if asked["can_override"] and st.button("Override the Critic"):
        resume({"decision": "override_approve"})
    if st.button("Abandon"):
        resume({"decision": "abandon"})


def plan_help_box(asked, state):
    st.warning(f"The Planner could not make a valid task list. {asked['error']}")
    if st.button("Try again"):
        resume({"decision": "retry"})
    if st.button("Stop"):
        resume({"decision": "stop"})


BOXES = {"conflict": conflict_box, "infeasible": infeasible_box,
         "escalate": escalate_box, "plan_help": plan_help_box}


def approval_buttons(state):
    approve, reject = st.columns(2)
    if approve.button("Approve", type="primary", key="approve"):
        resume({"decision": "approve"})
    if reject.button("Reject", key="reject"):
        resume({"decision": "reject"})
    with st.expander("Edit"):
        c = state["constraints"]
        budget = st.number_input("Budget (AED)", min_value=0.0, value=float(c["budget_aed"]))
        floor = st.number_input("Margin floor (%)", min_value=0.0, max_value=100.0, value=float(c["margin_floor_pct"]))
        retailers = st.multiselect("Retailers", c["retailers"], default=c["retailers"])
        start_date = st.text_input("Start date", value=c["start_date"])
        if st.button("Save changes and replan"):
            resume({"decision": "edit", "edits": {
                "budget_aed": budget, "margin_floor_pct": floor, "retailers": retailers, "start_date": start_date}})


def plan_card(state):
    plan = state.get("proposed_plan")
    if not plan:
        return
    st.subheader("Plan")
    st.write(f"Total spend {plan['total_spend_aed']:,.0f} AED. "
             f"Expected extra profit {plan['total_incremental_profit_aed']:,.0f} AED.")
    for promo in view.plan_details(plan, state["constraints"], state["rules"]):
        with st.container(border=True):
            for name, value in promo.items():
                st.write(f"{name}: {value}")
    st.caption("Gross margin depends only on price and unit cost, so the margin chance is 0% or 100%.")
    sources = view.citations(state)
    if sources:
        st.write("Sources")
    for source in sources:
        with st.expander(f"{source['doc']}, section {source['section']}"):
            st.text(source["text"])


def downloads(session):
    for name, label in (("promo.ics", "Download calendar (.ics)"), ("promo.docx", "Download document (.docx)")):
        with open(os.path.join(session.out_dir, name), "rb") as f:
            st.download_button(label, f.read(), file_name=name)


def decision_area(session):
    asked = session.asked
    if session.error:
        st.error(session.error)
    if asked and asked["type"] in BOXES:
        BOXES[asked["type"]](asked, session.state)
    plan_card(session.state)
    if asked and asked["type"] == "approval":
        approval_buttons(session.state)
    if session.approved:
        downloads(session)


def break_it(fault, tool):
    """Rerun the same request with one fault, keeping the old plan to
    compare against."""
    session = st.session_state.session
    before = session.plan
    constraints = {k: v for k, v in session.state["constraints"].items() if k != "unavailable_retailers"}
    faults = FaultInjector(
        fault=fault, crash_tool=tool, drop=before["promos"][0]["retailer"],
        new_budget_aed=round(before["total_spend_aed"] / 2),
    )
    say("user", f"Break it: {BREAKS[fault].lower()}")
    if start(session.message, faults=faults, overrides=constraints):
        st.session_state.broken = {"fault": fault, "before": before}


def sidebar():
    with st.sidebar:
        st.radio("Model", [MOCK, GEMINI], key="mode")
        st.caption("Mock is a fixed script and makes no API calls. A change applies to the next run.")
        st.subheader("Break it")
        session = st.session_state.get("session")
        ready = bool(session and session.plan)
        st.caption("Each button reruns the last goal with one fault. Run a goal first.")
        tool = st.selectbox("Tool to crash", ["optimiser", "rag", "simulator", "database"])
        for fault, label in BREAKS.items():
            if st.button(label, key=f"break_{fault}", disabled=not ready):
                break_it(fault, tool)
                st.rerun()


def break_report():
    broken = st.session_state.get("broken")
    if not broken:
        return
    session = st.session_state.session
    st.subheader(f"Break-it result: {BREAKS[broken['fault']].lower()}")
    st.write("Diagnosis")
    found = view.diagnoses(session.state.get("trace", []))
    for line in found or ["Nothing failed: the run did not meet the fault, or the plan was still valid."]:
        st.text(line)
    st.write("Plan before and after")
    st.table(view.compare(broken["before"], session.state.get("proposed_plan")))


def screen():
    st.title("Promo planner")
    st.caption("All products, retailers and figures are synthetic.")
    left, centre, right = st.columns([3, 5, 3])
    with centre:
        st.subheader("Task graph")
        st.session_state.graph_slot = st.empty()
    with left:
        chat_column()
    # drawn after the chat, so a run started there enables the buttons
    sidebar()
    session = st.session_state.get("session")
    with centre:
        if session:
            show_graph(session.state)
            break_report()
            decision_area(session)
        else:
            st.write("No run yet. Type a goal or pick an example.")
    with right:
        st.subheader("Agent trace")
        for entry in (session.state.get("trace", []) if session else []):
            st.text(f"v{entry['plan_version']}  {view.sentence(entry)}")


def main():
    st.set_page_config(page_title="Promo planner", layout="wide")
    st.session_state.setdefault("chat", [])
    try:
        if not os.path.exists(DEFAULT_DB_PATH):
            make_data = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "make_data.py")
            subprocess.run([sys.executable, make_data], check=True)
        screen()
    except Exception as exc:
        st.error(f"Something went wrong: {str(exc)[:300]}")


main()
