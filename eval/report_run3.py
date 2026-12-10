"""Build the run 3 summary. Calls no model.

  python -m eval.report_run3

Writes eval/results/summary_run3.md and .csv: the full system from
eval/real_run3/, the other three from run 1 re-scored. Earlier summaries are
not touched.
"""

import os

from eval import report
from eval.backend import calls_used
from eval.report_run2 import OTHERS, RUN1, RUN2, comparison, load, rescore, write
from eval.runner import HERE, load_scenarios
from eval.systems import SYSTEMS

RUN3 = os.path.join(HERE, "real_run3")

NOTES = [
    "## What this report compares", "",
    "**Only the full system was rerun. The chatbot, fixed workflow and single agent rows are run 1's saved outputs, "
    "re-scored (no model calls).** The full system's rows are run 3.", "",
    "Run 1 (`summary.md`) stays the primary result. Run 2 stays reported (`summary_run2.md`). Run 3 was made after "
    "seeing both, on the same 12 scenarios, so it is tuned to what failed there and is the weakest evidence of the "
    "three.", "",
    "## What changed after run 2, and why", "",
    "- Guardrail (a): code retrieves the policy rules, with the conflict check, before an optimise task if they are "
    "not already known. Why: in run 2 both conflicting-documents runs did not show both documents before planning.",
    "- Guardrail (b): an infeasible optimiser result carries a \"No valid plan exists\" message with the smallest "
    "relaxation. This was already shown to the user before; it adds an explicit message and a test, so it is not "
    "expected to change results by itself.",
    "- Not changed: when the Planner answers \"continue\" and also sends new tasks, the code ignores the new tasks.", "",
]


def main():
    order = [(s["id"], name) for s in load_scenarios() for name in SYSTEMS]
    run1 = load(RUN1)
    rescored = [rescore(r) for r in run1]
    run2 = [r for r in load(RUN2) if r["system"] == "full"]
    run3 = [r for r in load(RUN3) if r["system"] == "full"]
    others = [r for r in rescored if r["system"] in OTHERS]
    mixed = sorted(others + run3, key=lambda r: order.index((r["scenario"], r["system"])))
    columns = {"run 1, primary": run1, "run 1, re-scored": rescored, "run 2 (full only)": others + run2,
               "run 3 (full only)": mixed}
    total = calls_used(os.path.join(RUN3, "calls.json"))

    report.REAL = RUN3
    text = report.summary(mixed, total, NOTES + comparison(columns))
    text = text.replace("# Evaluation results:", "# Run 3, full system with two guardrails:")
    start = text.index("Runs saved:")
    end = text.index("\n", start)
    text = (text[:start] + f"Full system run 3: {len(run3)} of 12 runs saved. Run 3 made {total} model calls, "
            "cap 130." + text[end:])
    text += report.full_run_endings(run3, "From run 3.")
    done = {r["scenario"] for r in run3}
    missing = [s["id"] for s in load_scenarios() if s["id"] not in done]
    if missing:
        same = [r for r in run2 if r["scenario"] in done]
        text += "\n".join([
            "", "## Run 3 is incomplete", "",
            f"The Gemini free tier's daily limit (500 requests) stopped it. Not run: {', '.join(missing)}.",
            f"On the same {len(run3)} scenarios, run 2 passed {sum(r['passed'] for r in same)}/{len(same)} and run 3 "
            f"passed {sum(r['passed'] for r in run3)}/{len(run3)}. Do not compare run 3's rate with any 12-scenario "
            "rate.", ""])
    write("summary_run3", text, mixed)
    print(f"full run 3: {sum(r['passed'] for r in run3)}/{len(run3)} saved")


if __name__ == "__main__":
    main()
