"""Build the run 2 summary and re-score run 1. Calls no model.

  python -m eval.report_run2

Writes eval/results/summary_run2.md and .csv (full system from eval/real_run2/,
the other three from run 1 re-scored), and
summary_run1_rescored.md and .csv from run 1's saved outputs judged by the
current pass rule. Run 1's own files are not touched.
"""

import json
import os

from eval import pass_rule, report
from eval.backend import calls_used
from eval.runner import HERE, load_scenarios
from eval.systems import SYSTEMS

RUN1, RUN2 = os.path.join(HERE, "real"), os.path.join(HERE, "real_run2")

OTHERS = ["chatbot", "fixed", "single"]

CHANGES = [
    "## What this report compares", "",
    "**Only the full system was rerun. The chatbot, fixed workflow and single agent were NOT rerun for this "
    "comparison: their code did not change, so their rows are run 1's saved outputs, re-scored with the fixed pass "
    "rule (no model calls).** The full system's rows are run 2.", "",
    "Run 1 as scored by the locked rule (`summary.md`) is the primary result. Run 2 was made after seeing it, so it "
    "is a second, post-hoc run, not a replacement.", "",
    "## What changed after run 1", "",
    "- Planner prompt: states which agent owns each task kind. Why: in run 1 the model had to guess, and a wrong "
    "owner ended the run.",
    "- Planner and Analyst prompts: state the database tables and columns. Why: in run 1 the Analyst queried "
    "tables that do not exist.",
    "- Pass rule: a citation value of 0.6 now matches the document's \"60%\". Why: correct citations were rejected "
    "for their number format.",
    "- Runner: `--out` chooses the output folder. Why: to keep run 1 untouched.", "",
    "Not changed, and worth knowing: the single agent's tool help still calls the sales date column `week_start` "
    "(it is `week_start_date`) and omits `unit_cost_aed`. The pass rule's check that both conflicting documents "
    "were shown still compares the values as written, so 0.6 does not match 60 there.", "",
]


def rescore(result):
    """The same saved run, judged by the current pass rule."""
    scenario = next(s for s in load_scenarios() if s["id"] == result["scenario"])
    verdict = pass_rule.judge(scenario, result["record"])
    new = dict(result, **verdict)
    if new["fault_reached"] is not None:
        new["recovered"] = new["fault_reached"] and new["passed"]
    return new


def load(folder):
    report.REAL = folder
    return report.load_results()


def comparison(columns):
    lines = ["## Pass counts side by side", "", "| system | " + " | ".join(columns) + " |",
             "|---" * (len(columns) + 1) + "|"]
    for s in SYSTEMS:
        cells = []
        for results in columns.values():
            rows = [r for r in results if r["system"] == s]
            low, high = pass_rule.wilson(sum(r["passed"] for r in rows), len(rows))
            cells.append(f"{sum(r['passed'] for r in rows)}/{len(rows)} ({low:.0%}-{high:.0%})")
        lines.append(f"| {s} | " + " | ".join(cells) + " |")
    return lines + [""]


def write(name, text, results):
    with open(os.path.join(report.OUT, f"{name}.md"), "w") as f:
        f.write(text)
    report.write_csv(results, os.path.join(report.OUT, f"{name}.csv"))


def main():
    order = [(s["id"], name) for s in load_scenarios() for name in SYSTEMS]
    run1 = load(RUN1)
    rescored = [rescore(r) for r in run1]
    run2 = load(RUN2)
    flipped = [f"- {n['system']} / {n['scenario']}: {'FAIL to pass' if n['passed'] else 'pass to FAIL'}"
               for o, n in zip(run1, rescored) if o["passed"] != n["passed"]]
    notes = ["## Run 1, re-scored", "",
             "Run 1's saved outputs judged again with the citation-format fix. No model was called. Runs whose "
             "result changed:", "", *(flipped or ["- none"]), ""]
    report.REAL = RUN1
    write("summary_run1_rescored",
          report.summary(rescored, calls_used(os.path.join(RUN1, "calls.json")), notes)
          .replace("# Evaluation results:", "# Run 1, re-scored:"), rescored)

    others = [r for r in rescored if r["system"] in OTHERS]
    full = [r for r in run2 if r["system"] == "full"]
    mixed = sorted(others + full, key=lambda r: order.index((r["scenario"], r["system"])))
    extra = [r for r in run2 if r["system"] != "full"]
    total = calls_used(os.path.join(RUN2, "calls.json"))
    first = calls_used(os.path.join(RUN1, "calls.json"))
    columns = {"run 1, primary": run1, "run 1, re-scored": rescored,
               "main comparison (full: run 2; others: run 1 re-scored)": mixed}

    report.REAL = RUN2
    text = report.summary(mixed, total, CHANGES + comparison(columns))
    text = text.replace("# Evaluation results:", "# Full system run 2 against re-scored run 1:")
    start = text.index("Runs saved:")
    end = text.index("\n", start)
    text = (text[:start] + f"Full system run 2: {len(full)} of 12 runs saved. Run 2 made {total - first} model calls, "
            f"extra runs included; {total} of 500 counting run 1." + text[end:])
    text += report.full_run_endings(full, "From run 2.")
    text += "\n".join(["", "## Extra run 2 runs (not in the comparison above)", "",
                       "These finished before the decision to rerun only the full system. They are kept in "
                       "`eval/real_run2/` and are not counted in any figure above except the call total.", "",
                       "| system | runs saved | passed |", "|---|---|---|"]
                      + [f"| {s} | {len(rows)} of 12 | {sum(r['passed'] for r in rows)}/{len(rows)} |"
                         for s in OTHERS for rows in [[r for r in extra if r["system"] == s]] if rows]) + "\n"
    write("summary_run2", text, mixed)
    print(f"run 1 re-scored: {len(rescored)} runs, run 2 full: {len(full)} runs, {len(extra)} extra, in {report.OUT}")


if __name__ == "__main__":
    main()
