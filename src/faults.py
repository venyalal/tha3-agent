"""Injectable failures for the "break it" panel and for tests.

One FaultInjector is created per run with a single fault name (or
None). Each method is called from exactly one place in the pipeline:

  cut_budget         src.graph, when re-reading the budget constraint
                      after the first full pass (a true mid-run cut).
  crash_tool_once     src.analyst, right before calling the chosen
                      tool; raises once, then behaves normally.
  crash_tool_always   same spot; raises every time that tool is called.
  add_conflicting_doc src.analyst, when it builds the RAG index --
                      points it at docs_kb_conflict/ as well.
  drop_retailer       src.graph, same moment as cut_budget.
"""

import os

CUT_BUDGET = "cut_budget"
CRASH_TOOL_ONCE = "crash_tool_once"
CRASH_TOOL_ALWAYS = "crash_tool_always"
ADD_CONFLICTING_DOC = "add_conflicting_doc"
DROP_RETAILER = "drop_retailer"

ALL_FAULTS = [CUT_BUDGET, CRASH_TOOL_ONCE, CRASH_TOOL_ALWAYS, ADD_CONFLICTING_DOC, DROP_RETAILER]

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFLICT_FOLDER = os.path.join(_REPO_ROOT, "docs_kb_conflict")


class FaultInjector:
    def __init__(self, fault=None, crash_tool="simulator", drop="Qwikstop", new_budget_aed=50.0):
        self.fault = fault
        self.crash_tool = crash_tool
        self.drop = drop
        self.new_budget_aed = new_budget_aed
        self._crash_used = False
        self._budget_cut = False
        self._dropped = False

    def cut_budget(self, budget_aed):
        """Fires at most once per run: a real mid-run cut happens a single
        time, not on every later visit to the node that calls this."""
        if self.fault == CUT_BUDGET and not self._budget_cut:
            self._budget_cut = True
            return min(budget_aed, self.new_budget_aed)
        return budget_aed

    def maybe_crash(self, tool_name):
        if tool_name != self.crash_tool:
            return
        if self.fault == CRASH_TOOL_ALWAYS:
            raise RuntimeError(f"{tool_name} crashed (fault: crash_tool_always)")
        if self.fault == CRASH_TOOL_ONCE and not self._crash_used:
            self._crash_used = True
            raise RuntimeError(f"{tool_name} crashed (fault: crash_tool_once)")

    def rag_extra_folder(self):
        return CONFLICT_FOLDER if self.fault == ADD_CONFLICTING_DOC else None

    def dropped_retailer(self):
        """The retailer that disappears mid-run; fires at most once."""
        if self.fault == DROP_RETAILER and not self._dropped:
            self._dropped = True
            return self.drop
        return None
