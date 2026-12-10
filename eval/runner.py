"""Run every scenario on every system.

  python -m eval.runner           mock dry run, results in eval/mock/
  python -m eval.runner --real    real Gemini run, results in eval/real/

  python -m eval.runner --real --system full    one system only, so the four
                                                can run in parallel

Run the same command again after a stop: finished runs are skipped and the
call count carries on from calls.json.
"""

import argparse
import glob
import json
import os
import sys
import time

from eval import pass_rule
from eval.backend import TOTAL_CAP, CountedBackend, StopRun, calls_used, write_json
from eval.mock_model import MockModel
from eval.systems import SYSTEMS
from eval.user import EvalFaults, ScriptedUser, list_files
from src import llm

HERE = os.path.dirname(os.path.abspath(__file__))
RUN_CAP = 25
CALL_INTERVAL = 5.0  # seconds between real calls, all processes together (free tier: about 15 a minute)


def load_scenarios():
    with open(os.path.join(HERE, "scenarios.json")) as f:
        return json.load(f)


def run_one(scenario, system, run_dir, inner, ledger, cap, interval, sleep):
    """One system on one scenario. StopRun passes through; any other error
    is part of the result."""
    attempt = len(glob.glob(os.path.join(run_dir, "attempt_*"))) + 1
    folder = os.path.join(run_dir, f"attempt_{attempt}")
    out_dir = os.path.join(folder, "files")
    os.makedirs(out_dir)
    backend = CountedBackend(inner, ledger, os.path.join(folder, "raw.jsonl"), cap, interval, sleep)
    model = llm.configure(backend, max_calls=RUN_CAP, max_retries=0)
    user, faults = ScriptedUser(scenario, out_dir), EvalFaults(scenario)
    started, error, rejections = time.time(), None, []
    try:
        rejections = SYSTEMS[system](scenario, user, faults) or []
    except StopRun:
        raise
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc)[:500]}"
    record = {"turns": user.turns, "approved": user.approved, "files": list_files(out_dir)}
    verdict = pass_rule.judge(scenario, record)

    reached = None
    if "change" in scenario:
        reached = user.change_sent
    if "crash" in scenario:
        reached = faults.fired
    final_valid = user.approved is not None and not verdict["rules_broken"]
    return dict(
        verdict, scenario=scenario["id"], type=scenario["type"], system=system, error=error,
        fault_reached=reached, recovered=None if reached is None else reached and verdict["passed"],
        critic_wrong_to_right=sum(1 for r in rejections if not r["plan_was_valid"] and final_valid),
        critic_right_to_wrong=sum(1 for r in rejections if r["plan_was_valid"] and not final_valid),
        calls=backend.attempts, tokens=backend.tokens, seconds=round(time.time() - started, 2),
        record=record,
    )


def run_all(out_dir, make_backend, label, scenarios=None, systems=None, cap=TOTAL_CAP, interval=0.0,
            sleep=time.sleep):
    """Returns (results so far, reason for stopping or None). Runs go
    scenario by scenario, so a stop leaves the systems evenly covered."""
    ledger = os.path.join(out_dir, "calls.json")
    results, stopped = [], None
    for scenario in scenarios or load_scenarios():
        for system in systems or list(SYSTEMS):
            run_dir = os.path.join(out_dir, "runs", f"{scenario['id']}__{system}")
            done = os.path.join(run_dir, "result.json")
            if os.path.exists(done):
                with open(done) as f:
                    result = json.load(f)
                if result["model"] != label:
                    raise ValueError(f"{done} came from {result['model']}, not {label}: do not mix results")
                results.append(result)
                continue
            if stopped:
                continue
            try:
                result = run_one(scenario, system, run_dir, make_backend(scenario, system), ledger, cap,
                                 interval, sleep)
            except StopRun as exc:
                stopped = str(exc)
                continue
            result["model"] = label
            write_json(done, result)
            results.append(result)
    if systems is None:  # a one-system process would overwrite the others
        write_json(os.path.join(out_dir, "results.json"), results)
        with open(os.path.join(out_dir, "summary.md"), "w") as f:
            f.write(summary(results, label, calls_used(ledger)))
    return results, stopped


def summary(results, label, total_calls):
    systems = [s for s in SYSTEMS if any(r["system"] == s for r in results)]
    lines = [f"# Results: {label}", ""]
    if label == "mock":
        lines += ["MOCK DRY RUN. A scripted stand-in answered; these numbers say nothing about the systems.", ""]
    lines += [
        f"Runs finished: {len(results)}. Model calls counted on disk: {total_calls}.",
        "Small sample, 1 run per scenario: overlapping intervals are not evidence of a difference.", "",
        "| system | passed | 95% Wilson | rules broken | faults recovered/reached | Critic w>r / r>w "
        "| calls | tokens | seconds |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in systems:
        rows = [r for r in results if r["system"] == s]
        passed = sum(r["passed"] for r in rows)
        low, high = pass_rule.wilson(passed, len(rows))
        tokens = [r["tokens"] for r in rows if r["tokens"] is not None]
        critic = (f"{sum(r['critic_wrong_to_right'] for r in rows)} / "
                  f"{sum(r['critic_right_to_wrong'] for r in rows)}") if s == "full" else "-"
        lines.append(
            f"| {s} | {passed}/{len(rows)} | {low:.0%}-{high:.0%} | {sum(len(r['rules_broken']) for r in rows)} "
            f"| {sum(bool(r['recovered']) for r in rows)}/{sum(bool(r['fault_reached']) for r in rows)} "
            f"| {critic} | {sum(r['calls'] for r in rows)} | {sum(tokens) if tokens else 'not reported'} "
            f"| {sum(r['seconds'] for r in rows):.1f} |"
        )
    lines += ["", "| scenario | system | result | why |", "|---|---|---|---|"]
    for r in results:
        why = "; ".join(r["reasons"] + r["rules_broken"] + ([r["error"]] if r["error"] else []))
        why = why.replace("|", "/").replace("\n", " ")
        lines.append(f"| {r['scenario']} | {r['system']} | {'pass' if r['passed'] else 'FAIL'} | {why} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real", action="store_true", help="call Gemini (up to 500 calls in total)")
    parser.add_argument("--system", choices=list(SYSTEMS), help="run one system only")
    parser.add_argument("--out", default="real", help="folder under eval/ for a real run")
    args = parser.parse_args()
    if args.real:
        from dotenv import load_dotenv

        load_dotenv()
        gemini = llm.GeminiBackend()
        out_dir, label, interval = os.path.join(HERE, args.out), gemini.model, CALL_INTERVAL
        make_backend = lambda scenario, system: gemini
    else:
        out_dir, label, interval = os.path.join(HERE, "mock"), "mock", 0.0
        make_backend = MockModel
    results, stopped = run_all(out_dir, make_backend, label, interval=interval,
                               systems=[args.system] if args.system else None)
    print(f"{len(results)} runs finished, results in {out_dir}")
    if stopped:
        print(f"stopped: {stopped}\nRun the same command again to continue.")
        sys.exit(1)


if __name__ == "__main__":
    main()
