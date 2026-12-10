"""The Streamlit screen. Left: chat. Centre: task graph and plan.
Right: agent trace. Sidebar: model switch and the break-it panel.
"""

import html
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


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Instrument+Serif&display=swap');
html, body, [class*="css"] {font-family: Inter, system-ui, sans-serif;}
.stApp {background: radial-gradient(1200px 500px at 70% -10%, rgba(139,124,255,0.18), transparent 60%),
  radial-gradient(900px 400px at 0% 0%, rgba(34,211,238,0.08), transparent 60%), #0A0A0C;}
.block-container {padding-top: 1.2rem; padding-bottom: 3rem; max-width: 1560px;}
header[data-testid="stHeader"] {background: transparent;}
.hero {position:relative; padding:46px 8px 34px 8px; margin-bottom:10px; border-bottom:1px solid rgba(255,255,255,0.07);}
.hero .k {font-size:0.72rem; letter-spacing:0.28em; text-transform:uppercase; color:#8B8B96;}
.hero .k .dot {display:inline-block; width:7px; height:7px; border-radius:50%; background:#22D3EE;
  margin-right:10px; box-shadow:0 0 12px #22D3EE; animation:pulse 1.8s infinite;}
.hero h1 {font-family:'Instrument Serif', Georgia, serif; font-weight:400; font-size:3.6rem; line-height:1.02;
  margin:14px 0 10px 0; letter-spacing:-0.02em;
  background:linear-gradient(90deg,#FFFFFF 0%,#C9C2FF 45%,#7DD3FC 100%); -webkit-background-clip:text; color:transparent;}
.hero p {color:#9A9AA6; max-width:720px; font-size:1rem; margin:0;}
.stats {display:flex; gap:10px; margin-top:22px; flex-wrap:wrap;}
.stat {border:1px solid rgba(255,255,255,0.09); background:rgba(255,255,255,0.03); border-radius:999px;
  padding:7px 14px; font-size:0.78rem; color:#C8C8D0;}
.stat b {color:#FFFFFF; font-weight:600;}
.stat.on {border-color:rgba(139,124,255,0.6); box-shadow:0 0 18px rgba(139,124,255,0.25);}
@keyframes pulse {0%{opacity:1} 50%{opacity:0.35} 100%{opacity:1}}
@keyframes rise {from{opacity:0; transform:translateY(8px)} to{opacity:1; transform:none}}
.label {display:flex; align-items:baseline; gap:12px; margin:2px 0 14px 0;}
.label .n {font-family:'Instrument Serif', Georgia, serif; font-size:1.6rem; color:#8B7CFF;}
.label .t {font-size:0.72rem; font-weight:600; letter-spacing:0.24em; text-transform:uppercase; color:#A1A1AA;}
div[data-testid="stVerticalBlockBorderWrapper"] {background:rgba(20,20,24,0.72); border:1px solid rgba(255,255,255,0.07) !important;
  border-radius:18px; backdrop-filter: blur(6px); animation: rise .5s ease both;}
.tr {display:flex; gap:12px; padding:10px 0; border-bottom:1px solid rgba(255,255,255,0.05); font-size:0.85rem;
  line-height:1.4; color:#D4D4DA; animation: rise .4s ease both;}
.tr .v {color:#5E5E6A; font-variant-numeric:tabular-nums; min-width:22px;}
.badge {display:inline-block; font-size:0.64rem; font-weight:700; letter-spacing:0.06em; text-transform:uppercase;
  padding:2px 8px; border-radius:6px; margin-right:8px;}
.b-planner {background:rgba(139,124,255,0.16); color:#B9AEFF;} .b-analyst {background:rgba(52,211,153,0.14); color:#6EE7B7;}
.b-critic {background:rgba(248,113,113,0.15); color:#FCA5A5;} .b-user {background:rgba(251,191,36,0.14); color:#FCD34D;}
.b-faults {background:rgba(232,121,249,0.14); color:#F0ABFC;} .b-guardrail {background:rgba(255,255,255,0.08); color:#D4D4D8;}
div[data-testid="stMetric"] {background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.07); border-radius:14px; padding:12px 14px;}
div[data-testid="stMetricValue"] {font-family:'Instrument Serif', Georgia, serif; font-size:1.65rem; color:#FFFFFF;}
div[data-testid="stMetricLabel"] p {font-size:0.7rem; letter-spacing:0.14em; text-transform:uppercase; color:#8B8B96;}
section[data-testid="stSidebar"] {background:#0D0D10; border-right:1px solid rgba(255,255,255,0.06);}
section[data-testid="stSidebar"] .stButton button {width:100%; text-align:left; border-radius:10px;
  border:1px solid rgba(255,255,255,0.08); background:rgba(255,255,255,0.02); transition:all .2s;}
section[data-testid="stSidebar"] .stButton button:hover {border-color:#F87171; color:#FCA5A5; box-shadow:0 0 14px rgba(248,113,113,0.25);}
.stButton button {border-radius:10px; transition:all .2s;}
.stButton button:hover {border-color:#8B7CFF; box-shadow:0 0 16px rgba(139,124,255,0.3);}
.stButton button[kind="primary"] {background:linear-gradient(90deg,#8B7CFF,#22D3EE); border:none; color:#0A0A0C; font-weight:600;}
.empty {color:#6B6B76; padding:56px 0; text-align:center; font-family:'Instrument Serif', Georgia, serif; font-size:1.3rem;}
.empty .shim {background:linear-gradient(90deg,#3F3F46 0%,#A1A1AA 50%,#3F3F46 100%); background-size:200% 100%;
  -webkit-background-clip:text; color:transparent; animation:shim 2.4s linear infinite;}
@keyframes shim {from{background-position:200% 0} to{background-position:-200% 0}}
</style>
"""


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
            st.caption(f"Plan version {state['plan_version']} · green done · amber next · "
                       "grey waiting · red failed")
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
    st.markdown('<div class="label"><span class="n">01</span><span class="t">Brief</span></div>', unsafe_allow_html=True)
    for key, label in EXAMPLES.items():
        if st.button(label, key=f"example_{key}", use_container_width=True):
            new_request(GOALS[key][0])
    text = st.chat_input("State a goal or ask a follow-up question")
    if text:
        handle_chat(text)
    for who, line in st.session_state.chat:
        with st.chat_message(who):
            st.markdown(line)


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
    st.markdown('<div class="label"><span class="n">04</span><span class="t">Proposed plan</span></div>', unsafe_allow_html=True)
    details = view.plan_details(plan, state["constraints"], state["rules"])
    a, b, c, d = st.columns(4)
    a.metric("Promos", len(details))
    b.metric("Spend, AED", f"{plan['total_spend_aed']:,.0f}")
    c.metric("Budget, AED", f"{state['constraints']['budget_aed']:,.0f}")
    d.metric("Profit, AED", f"{plan['total_incremental_profit_aed']:,.0f}")
    st.dataframe(details, hide_index=True, use_container_width=True)
    sources = view.citations(state)
    if sources:
        st.markdown('<div class="label"><span class="n">05</span><span class="t">Sources used</span></div>', unsafe_allow_html=True)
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
        st.markdown('<div class="label"><span class="t">Model</span></div>', unsafe_allow_html=True)
        st.radio("Model", [MOCK, GEMINI], key="mode", label_visibility="collapsed")
        st.caption("Mock is a fixed script and makes no API calls. A change applies to the next run.")
        st.divider()
        st.markdown('<div class="label"><span class="t">Break it</span></div>', unsafe_allow_html=True)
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
    st.markdown(f'<div class="label"><span class="n">!</span><span class="t">Break-it result: ' + BREAKS[broken["fault"]].lower() + '</span></div>', unsafe_allow_html=True)
    st.markdown("**Diagnosis**")
    found = view.diagnoses(session.state.get("trace", []))
    for line in found or ["Nothing failed: the run did not meet the fault, or the plan was still valid."]:
        st.text(line)
    st.markdown("**Plan before and after**")
    st.table(view.compare(broken["before"], session.state.get("proposed_plan")))


def header(session):
    mode = st.session_state.get("mode", MOCK)
    version = session.state.get("plan_version", 0) if session else 0
    calls = session.state.get("model_calls") if session else None
    status = "Waiting for you" if session and session.asked else ("Approved" if session and session.approved else ("Finished" if session else "Ready"))
    st.markdown(
        '<div class="hero"><div class="k"><span class="dot"></span>Agentic promotion planner</div>'
        '<h1>Promotions planned, checked<br>and approved by you.</h1>'
        '<p>A Planner builds the task graph, an Analyst runs the tools, and a Critic recomputes every number '
        'before a plan reaches you. All products, retailers and figures are synthetic.</p>'
        f'<div class="stats"><span class="stat on">Model <b>{mode}</b></span>'
        f'<span class="stat">Plan <b>v{version}</b></span><span class="stat">Status <b>{status}</b></span></div></div>',
        unsafe_allow_html=True)


def trace(session):
    entries = session.state.get("trace", []) if session else []
    if not entries:
        st.markdown('<div class="empty"><span class="shim">Agent steps appear here</span></div>', unsafe_allow_html=True)
        return
    rows = []
    for e in entries:
        who = e["agent"] if e["agent"] in ("planner", "analyst", "critic", "user", "faults", "guardrail") else "guardrail"
        name = view.AGENTS.get(e["agent"], e["agent"])
        sentence = view.sentence(e)
        if sentence.startswith(name + " "):
            sentence = sentence[len(name) + 1:]
        text = html.escape(sentence[:1].upper() + sentence[1:])
        rows.append(f'<div class="tr"><span class="v">v{e["plan_version"]}</span>'
                    f'<span><span class="badge b-{who}">{name}</span>{text}</span></div>')
    st.markdown("".join(rows), unsafe_allow_html=True)


def screen():
    st.markdown(CSS, unsafe_allow_html=True)
    head_slot = st.empty()
    left, centre, right = st.columns([3, 5, 3], gap="medium")
    with centre:
        main_box = st.container(border=True)
        with main_box:
            st.markdown('<div class="label"><span class="n">02</span><span class="t">Task graph</span></div>', unsafe_allow_html=True)
            st.session_state.graph_slot = st.empty()
    with left:
        with st.container(border=True):
            chat_column()
    # drawn after the chat, so a run started there enables the buttons
    sidebar()
    session = st.session_state.get("session")
    with centre:
        with main_box:
            if session:
                show_graph(session.state)
                break_report()
                decision_area(session)
            else:
                st.markdown('<div class="empty"><span class="shim">Pick an example or describe a goal to begin</span></div>', unsafe_allow_html=True)
    with right:
        with st.container(border=True):
            st.markdown('<div class="label"><span class="n">03</span><span class="t">Agent trace</span></div>', unsafe_allow_html=True)
            trace(session)
    with head_slot.container():
        header(st.session_state.get("session"))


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
