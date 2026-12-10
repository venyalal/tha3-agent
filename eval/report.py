"""Build eval/results/ from the saved real runs. Calls no model.

  python -m eval.report

Writes summary.md, summary.csv and two readable traces of the full system.
The agent steps in a trace come from replaying the graph on the saved model
replies, and the replay is checked against what the run recorded.
"""

import csv
import json
import os
import tempfile

from eval import pass_rule, systems
from eval.backend import calls_used
from eval.runner import HERE, RUN_CAP, load_scenarios
from eval.user import EvalFaults, ScriptedUser
from src import llm

REAL = os.path.join(HERE, "real")
OUT = os.path.join(HERE, "results")
TRACED = ["change_budget", "conflict_discount"]
COLUMNS = ["scenario", "type", "system", "model", "passed", "crashed", "reasons", "rules_broken", "error",
           "fault_reached", "recovered", "critic_wrong_to_right", "critic_right_to_wrong", "calls", "tokens",
           "seconds"]


def run_dir(scenario_id, system):
    return os.path.join(REAL, "runs", f"{scenario_id}__{system}")


def load_results():
    results = []
    for scenario in load_scenarios():
        for system in systems.SYSTEMS:
            path = os.path.join(run_dir(scenario["id"], system), "result.json")
            if os.path.exists(path):
                with open(path) as f:
                    results.append(json.load(f))
    return results


def why(result):
    parts = result["reasons"] + result["rules_broken"] + ([result["error"]] if result["error"] else [])
    return "; ".join(parts).replace("|", "/").replace("\n", " ")


def run1_notes(model):
    return [
        "## Model and runner changes", "",
        f"All four systems used `{model}` on the Gemini API free tier.", "",
        "Why this model:", "",
        "- `gemini-3.8-flash` (newest Flash) answered 503 \"high demand\" to every call.",
        "- `gemini-3.6-flash` answered, but its free tier allows 20 requests a day, too few for 48 runs. The 4 runs "
        "saved with it are in `eval/real_old/` and are not counted here.",
        "- `gemini-2.5-flash`, `gemini-2.0-flash` and `gemini-2.5-flash-lite` returned 404 (not available to this "
        "key); `gemini-3.7-flash` and `gemini-3.1-flash-lite` returned 503 when tried.",
        "- `gemini-3.5-flash-lite` answered. It is a Lite model, so these results may not carry over to larger "
        "Flash models.", "",
        "Runner changes (the locked plan, scenarios and pass rule are unchanged):", "",
        "- The four systems ran as four processes (`--system`), sharing the call counter through a file lock.",
        "- Calls start at least 5 seconds apart across all processes (was 6 seconds in one process).",
        "- On 503 or 429 the same call is retried inside the same run, waiting 5 to 120 seconds, up to 8 times "
        "(was 4). Retries count towards the 500.", "",
    ]


def summary(results, total_calls, notes=None):
    names = [s for s in systems.SYSTEMS if any(r["system"] == s for r in results)]
    by = {s: [r for r in results if r["system"] == s] for s in names}
    lines = [
        f"# Evaluation results: {results[0]['model']}", "",
        f"Runs saved: {len(results)} of 48. Model calls counted on disk: {total_calls} of 500, "
        f"{sum(r['calls'] for r in results)} of them in saved runs (the rest were in attempts cut short and redone).",
        "Failed and crashed runs are included. Small sample (1 run per scenario and system): no significance "
        "claims beyond the intervals.", "",
        *(notes or run1_notes(results[0]["model"])),
        "## Pass rate", "", "| system | passed | rate | 95% Wilson | crashed runs |", "|---|---|---|---|---|",
    ]
    for s, rows in by.items():
        passed = sum(r["passed"] for r in rows)
        low, high = pass_rule.wilson(passed, len(rows))
        lines.append(f"| {s} | {passed}/{len(rows)} | {passed / len(rows):.0%} | {low:.0%}-{high:.0%} "
                     f"| {sum(bool(r['error']) for r in rows)} |")

    lines += ["", "## Pass or fail by scenario", "", "| scenario | " + " | ".join(names) + " |",
              "|---" * (len(names) + 1) + "|"]
    found = {(r["scenario"], r["system"]): r for r in results}
    for scenario in load_scenarios():
        cells = [("pass" if found[scenario["id"], s]["passed"] else "FAIL") if (scenario["id"], s) in found
                 else "not run" for s in names]
        lines.append(f"| {scenario['id']} | " + " | ".join(cells) + " |")

    lines += ["", "## Why runs failed", "", "| scenario | system | reasons, rules broken, errors |", "|---|---|---|"]
    lines += [f"| {r['scenario']} | {r['system']} | {why(r)} |" for r in results if not r["passed"]]

    lines += ["", "## Rules broken", "", "| system | scenario | rule |", "|---|---|---|"]
    broken = [f"| {r['system']} | {r['scenario']} | {rule.replace('|', '/')} |"
              for s in names for r in by[s] for rule in r["rules_broken"]]
    lines += broken or ["| none | | |"]

    lines += ["", "## Recovery after faults", "",
              "Faults are the mid-run changes and tool crashes. Recovered means the fault was reached and the run "
              "still passed.", "", "| system | scenario | fault reached | recovered |", "|---|---|---|---|"]
    for s in names:
        lines += [f"| {s} | {r['scenario']} | {'yes' if r['fault_reached'] else 'no'} "
                  f"| {'yes' if r['recovered'] else 'no'} |" for r in by[s] if r["fault_reached"] is not None]

    full = by["full"]
    lines += ["", "## Critic (full system only)", "",
              f"Wrong plan turned right after a rejection: {sum(r['critic_wrong_to_right'] for r in full)}. "
              f"Right plan turned wrong: {sum(r['critic_right_to_wrong'] for r in full)}."]

    lines += ["", "## Cost", "", "Seconds include the waits between calls (shared with the other systems) and any retry backoff.", "",
              "| system | calls | tokens | seconds |", "|---|---|---|---|"]
    for s, rows in by.items():
        lines.append(f"| {s} | {sum(r['calls'] for r in rows)} | {sum(r['tokens'] or 0 for r in rows)} "
                     f"| {sum(r['seconds'] for r in rows):.1f} |")
    return "\n".join(lines) + "\n"


def write_csv(results, path):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for r in results:
            row = dict(r, crashed=bool(r["error"]), reasons="; ".join(r["reasons"]),
                       rules_broken="; ".join(r["rules_broken"]))
            writer.writerow(row)


class Replay:
    def __init__(self, replies):
        self.replies = list(replies)

    def generate(self, prompt, tag):
        saved = self.replies.pop(0)
        if saved["tag"] != tag:
            raise llm.LLMError(f"replay out of step: expected {saved['tag']}, got {tag}")
        return saved["reply"]


def replay_full(scenario, replies):
    """Run the graph again on the saved replies. Returns (agent steps, user turns)."""
    states, build = [], systems.build_graph

    def recording_graph(**kwargs):
        app = build(**kwargs)
        stream = app.stream

        def keep_states(*args, **kw):
            for state in stream(*args, **kw):
                states.append(state)
                yield state

        app.stream = keep_states
        return app

    systems.build_graph = recording_graph
    llm.configure(Replay(replies), max_calls=RUN_CAP, max_retries=0)
    try:
        with tempfile.TemporaryDirectory() as out_dir:
            user = ScriptedUser(scenario, out_dir)
            try:
                systems.full(scenario, user, EvalFaults(scenario))
            except Exception as exc:
                print(f"replay of {scenario['id']} ended with {type(exc).__name__}: {exc}")
    finally:
        systems.build_graph = build
    return (states[-1]["trace"] if states else []), user.turns


RUN1_ENDINGS = (
    "None of these crashed, so nothing was fixed or rerun. Two gaps in the full system's prompts show up here: "
    "the Planner prompt does not say which agent owns each task kind (the code rejects a wrong owner), and the "
    "Analyst prompt does not give the database tables. The full system's score reflects these gaps and does not "
    "isolate the value of having three agents."
)


def full_run_endings(results, intro=RUN1_ENDINGS):
    """The last agent step of every failed full-system run, from a replay."""
    scenarios = {s["id"]: s for s in load_scenarios()}
    lines = [
        "", "## How the failed full-system runs ended", "", intro, "",
        "| scenario | last step |", "|---|---|",
    ]
    for r in results:
        if r["system"] != "full" or r["passed"]:
            continue
        folder = run_dir(r["scenario"], "full")
        attempt = max((d for d in os.listdir(folder) if d.startswith("attempt_")), key=lambda d: int(d[8:]))
        with open(os.path.join(folder, attempt, "raw.jsonl")) as f:
            calls = [json.loads(line) for line in f]
        last = replay_full(scenarios[r["scenario"]], [c for c in calls if "reply" in c])[0][-1]
        reason = str(last["reason"])[:200].replace("|", "/").replace("\n", " ")
        lines.append(f"| {r['scenario']} | {last['agent']} {last['action']}: {reason} |")
    return "\n".join(lines) + "\n"


def pretty(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return value
    return json.dumps(value, indent=2, default=str)


def trace_text(scenario):
    folder = run_dir(scenario["id"], "full")
    with open(os.path.join(folder, "result.json")) as f:
        result = json.load(f)
    attempt = max((d for d in os.listdir(folder) if d.startswith("attempt_")), key=lambda d: int(d[8:]))
    with open(os.path.join(folder, attempt, "raw.jsonl")) as f:
        calls = [json.loads(line) for line in f]
    steps, turns = replay_full(scenario, [c for c in calls if "reply" in c])
    same = [(t["kind"], t["promos"]) for t in turns] == [(t["kind"], t["promos"]) for t in result["record"]["turns"]]

    lines = [f"FULL SYSTEM TRACE: {scenario['id']} ({result['model']})", "",
             f"User message: {scenario['message']}",
             f"Result: {'PASS' if result['passed'] else 'FAIL'}" + (f" ({why(result)})" if why(result) else ""),
             f"Model calls: {result['calls']}  tokens: {result['tokens']}  seconds: {result['seconds']}", "",
             "=== 1. What the user saw and answered ==="]
    for number, t in enumerate(result["record"]["turns"], 1):
        lines += ["", f"[turn {number}: {t['kind']}] system: {t['text']}"]
        for key in ("promos", "conflicts", "citations"):
            if t[key]:
                lines += [f"  {key}:"] + [f"    {json.dumps(item)}" for item in t[key]]
        lines.append(f"  user: {t['reply']}")

    lines += ["", "=== 2. Agent steps (replayed from the saved replies) ===",
              "Replay matches the recorded turns and plans: " + ("yes" if same else "NO"), ""]
    for number, e in enumerate(steps, 1):
        lines.append(f"{number:>3}. {e['agent']} / {e['action']}" + (f" / {e['tool']}" if e["tool"] else ""))
        for key in ("arguments", "reason", "result_summary", "diff"):
            if e.get(key):
                lines.append(f"       {key}: {json.dumps(e[key], default=str)}")

    lines += ["", "=== 3. Every model call, in order ==="]
    for number, c in enumerate(calls, 1):
        lines += ["", f"--- call {number}: {c['tag']} ---", "PROMPT:", c["prompt"], "",
                  "REPLY:" if "reply" in c else "ERROR:", pretty(c.get("reply", c.get("error")))]
    return "\n".join(lines) + "\n"


def main():
    os.makedirs(OUT, exist_ok=True)
    results = load_results()
    with open(os.path.join(OUT, "summary.md"), "w") as f:
        f.write(summary(results, calls_used(os.path.join(REAL, "calls.json"))) + full_run_endings(results))
    write_csv(results, os.path.join(OUT, "summary.csv"))
    for scenario in load_scenarios():
        if scenario["id"] in TRACED:
            with open(os.path.join(OUT, f"trace_full_{scenario['id']}.txt"), "w") as f:
                f.write(trace_text(scenario))
    print(f"{len(results)} runs summarised in {OUT}")


if __name__ == "__main__":
    main()
