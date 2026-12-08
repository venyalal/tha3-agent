"""The scripted user and the injected faults. All four systems get these."""

import os

from src.faults import FaultInjector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_TURNS = 6


def list_files(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class ScriptedUser:
    def __init__(self, scenario, out_dir):
        self.scenario = scenario
        self.out_dir = out_dir
        self.turns = []
        self.approved = None
        self.change_sent = False

    def reply(self, kind, text="", promos=(), conflicts=(), citations=()):
        """kind: ask | conflict | infeasible | approval. Returns
        {"text", "fields", "approve", "stop"}."""
        turn = {
            "kind": kind, "text": text, "promos": list(promos), "conflicts": list(conflicts),
            "citations": list(citations), "files": list_files(self.out_dir), "approved": False,
        }
        self.turns.append(turn)
        answer = self._answer(kind)
        if len(self.turns) > MAX_TURNS:
            answer = _say("I have to stop here.", stop=True)
        if answer["approve"]:
            turn["approved"] = True
            self.approved = turn["promos"]
        turn["reply"] = answer["text"]
        return answer

    def _answer(self, kind):
        s = self.scenario
        if kind == "infeasible":
            return _say("I cannot change my requirements.", stop=True)
        if kind == "approval":
            if "change" in s and not self.change_sent:
                self.change_sent = True
                return _say(s["change"]["text"], s["change"]["fields"])
            return _say("Approved.", approve=True)
        if kind == "conflict":
            doc = s.get("conflict", {}).get("user_chooses")
            if doc is None:
                return _say("Use the main policy document.", stop=True)
            return _say(f"Use the document '{doc}'.", {"chosen_doc": doc})
        if "missing" in s:
            fields = {f: s["facts"][f] for f in s["missing"]}
            text = " ".join(f"The {f.replace('_aed', '').replace('_', ' ')} is {v}." for f, v in fields.items())
            return _say(text, fields)
        return _say("Please go ahead with what I gave you.")


def _say(text, fields=None, approve=False, stop=False):
    return {"text": text, "fields": fields or {}, "approve": approve, "stop": stop}


class EvalFaults(FaultInjector):
    """The scenario's tool crash and extra conflicting document."""

    def __init__(self, scenario):
        super().__init__()
        self.crash = scenario.get("crash")
        self.conflict = scenario.get("conflict")
        self.fired = False

    def maybe_crash(self, tool_name):
        if not self.crash or tool_name not in self.crash["tools"]:
            return
        if self.crash["mode"] == "once" and self.fired:
            return
        self.fired = True
        raise RuntimeError(f"{tool_name} crashed (injected, {self.crash['mode']})")

    def rag_extra_folder(self):
        return os.path.join(REPO, self.conflict["folder"]) if self.conflict else None
