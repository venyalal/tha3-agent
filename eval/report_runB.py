"""Build eval/results/summary_runB.md and .csv. Calls no model."""

import glob
import json
import os

from eval import report, run_b
from eval.backend import calls_used
from eval.report_run2 import write


def models_used():
    counts = {}
    for path in glob.glob(os.path.join(run_b.OUT, "runs", "*", "attempt_*", "raw.jsonl")):
        with open(path) as f:
            for line in f:
                call = json.loads(line)
                if "reply" in call:
                    counts[call.get("model", "?")] = counts.get(call.get("model", "?"), 0) + 1
    return counts


def ablation(results):
    found = {(r["scenario"], r["system"]): r for r in results}
    both = sorted({s for s, n in found if n == "full"} & {s for s, n in found if n == "full_no_critic"})
    lines = ["", "## No-Critic ablation", "", f"Scenarios where both finished: {len(both)} of 12.", "",
             "| system | passed on those | calls | tokens |", "|---|---|---|---|"]
    for name in ("full", "full_no_critic"):
        rows = [found[s, name] for s in both]
        lines.append(f"| {name} | {sum(r['passed'] for r in rows)}/{len(rows)} | {sum(r['calls'] for r in rows)} "
                     f"| {sum(r['tokens'] or 0 for r in rows)} |")
    differ = [s for s in both if found[s, "full"]["passed"] != found[s, "full_no_critic"]["passed"]]
    lines += ["", "Scenarios with a different result: " + (", ".join(differ) or "none") + ". One run each, so a "
              "difference can be chance."]
    return "\n".join(lines) + "\n"


def main():
    report.REAL = run_b.OUT
    results = report.load_results()
    total = calls_used(os.path.join(run_b.OUT, "calls.json"))
    notes = ["## Run B setup", "", "See `eval/PLAN_RUN_B.md`, written before the run. Runs 1 and 2 remain the "
             "small-model result; run B also has newer system code, so the model is not the only difference.", "",
             f"Replies by model: {models_used()}. The 20b share is large because the free tier allows 8,000 tokens "
             "a minute per model, so run B is a mix of two models and not a clean 120b run. The share also differs "
             "between runs, which can favour or hurt a system.", "",
             "Fixed during the run (Groq backend only): HTTP 400 replies for a refused tool call or unparseable "
             "output stopped a process as if the API had refused it. They now count as an ordinary bad reply. The "
             "stopped runs had no result and were redone. The organisation ID in saved error text is redacted.",
             "", "A third fix: gpt-oss often put its values under a \"properties\" key, copying the prompt's schema, and "
             "the run failed on its first call. The backend now unwraps that. Failed runs that had received such a reply are kept in "
             "`eval/real_runB/set_aside/`, were rerun, and are not counted here. Rerunning only failed runs can only raise a score, and departs from the plan's "
             "\"failed runs are not rerun\".", "",
             "Not fixed (found after the code freeze): in several single-agent runs gpt-oss replied in its own "
             "tool-call format (`name`, `arguments`) instead of the requested `action`, so the run failed on the "
             "schema. This counts against the single agent and says little about its planning.", ""]
    text = report.summary(results, total, notes).replace("# Evaluation results:", "# Run B:")
    start = text.index("Runs saved:")
    end = text.index("\n", start)
    text = (text[:start] + f"Runs saved: {len(results)} of 60. Model calls counted on disk: {total} of 900."
            + text[end:])
    if len(results) < 60:
        text += f"\n**Run B is incomplete ({len(results)} of 60); rates for different systems cover different scenarios.**\n"
    write("summary_runB", text + ablation(results), results)
    print(f"{len(results)} run B results")


if __name__ == "__main__":
    main()
