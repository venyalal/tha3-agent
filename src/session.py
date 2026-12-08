"""One planning run as the app sees it: the graph, its model, its faults
and the latest state. No Streamlit in here."""

import tempfile
import uuid

from langgraph.types import Command

from src import llm
from src.app_mock import AppMock, read_request
from src.faults import FaultInjector
from src.graph import build_graph
from src.state import new_state

MOCK, GEMINI = "Mock", "Gemini"


def make_backend(mode, message):
    if mode == MOCK:
        return AppMock(message)
    from dotenv import load_dotenv

    load_dotenv()
    return llm.GeminiBackend()


class Session:
    def __init__(self, message, mode=MOCK, faults=None, overrides=None):
        self.message, self.mode = message, mode
        backoff = 0.0 if mode == MOCK else 5.0
        self.model = llm.LLM(make_backend(mode, message), backoff_seconds=backoff)
        self.out_dir = tempfile.mkdtemp(prefix="tha3_app_")
        self.app = build_graph(faults=faults or FaultInjector())
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 150}
        self.overrides = overrides or {}
        self.state = {}
        self.plan = None  # the last plan proposed, kept for comparisons
        self.error = ""

    def start(self, on_update=None):
        self._run(dict(new_state(self.message, out_dir=self.out_dir), overrides=self.overrides), on_update)

    def answer(self, value, on_update=None):
        self._run(Command(resume=value), on_update)

    def _run(self, step, on_update):
        """Run until the graph ends or needs the user. Any failure becomes
        a plain message in self.error."""
        llm.use(self.model)
        self.error = ""
        try:
            for values in self.app.stream(step, config=self.config, stream_mode="values"):
                self.state = {k: v for k, v in values.items() if k != "__interrupt__"}
                self.plan = self.state.get("proposed_plan") or self.plan
                if on_update:
                    on_update(self.state)
        except llm.CallCapExceeded as exc:
            self.error = f"The run stopped: {exc}."
        except Exception as exc:
            self.error = f"The run stopped on an error: {str(exc)[:300]}"

    @property
    def asked(self):
        """The question waiting for the user, if any."""
        if self.error or self.state.get("done"):
            return None
        return self.state.get("pending")

    @property
    def approved(self):
        return any(a["decision"] == "approve" for a in self.state.get("approvals", []))


def reply_from_text(session, text):
    """Turn a chat message into an answer for the pending question, or
    None if it is a follow-up question rather than an answer."""
    asked = session.asked
    if not asked:
        return None
    if asked["type"] == "question":
        return {"answer": text, "constraints": read_request(text)}
    if text.strip().endswith("?"):
        return None
    changes = read_request(text)
    if asked["type"] == "missing_info":
        return changes or None
    if asked["type"] == "approval" and changes:
        return {"decision": "edit", "edits": changes}
    return None
