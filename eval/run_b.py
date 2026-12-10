"""Run B (see PLAN_RUN_B.md): five systems on the locked scenarios, Groq.

  python -m eval.run_b --system NAME     resumable, results in eval/real_runB/
"""

import argparse
import os

from eval import runner, systems
from src import llm

OUT = os.path.join(runner.HERE, "real_runB")
CAP = 900
INTERVAL = 2.5  # seconds between calls across processes (30 a minute allowed)


def full_no_critic(scenario, user, faults):
    original = systems.build_graph
    systems.build_graph = lambda **kw: original(no_critic=True, **kw)
    try:
        return systems.full(scenario, user, faults)
    finally:
        systems.build_graph = original


systems.SYSTEMS["full_no_critic"] = full_no_critic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system", choices=list(systems.SYSTEMS), required=True)
    args = parser.parse_args()
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(runner.HERE), ".env"))
    os.environ["LLM_PROVIDER"] = "groq"
    backend = llm.make_backend()
    results, stopped = runner.run_all(OUT, lambda s, n: backend, backend.model, systems=[args.system], cap=CAP,
                                      interval=INTERVAL)
    print(f"{args.system}: {len(results)} runs finished" + (f"; stopped: {stopped[:600]}" if stopped else ""))
    raise SystemExit(1 if stopped else 0)


if __name__ == "__main__":
    main()
