# THA-3: Agentic FMCG Promo Planner (BITS F471)

A synthetic promo-planning assistant for an invented chocolate brand,
"Cocoa Dune", sold through three invented UAE retailers. The repo has
two layers: a foundation layer (synthetic data, promo simulator,
database tool, RAG, calendar/document writers) and an agents layer
(Planner, Analyst, Critic, running as a LangGraph loop with human
interrupts). There is no Streamlit UI yet. The agents layer runs on a
scripted mock LLM backend only; it makes zero real API calls.

All data, brands, retailers and figures are synthetic/invented. No
Mondelez or other real company data is used anywhere in this project.

## Layout
Foundation (no agents, no LLM calls):
- `data/make_data.py` -- generates `data/promo.db` (SQLite) and
  `data/truth.json` (the elasticities/lifts used to generate the data;
  the app code never reads this file).
- `src/tools/database.py` -- read-only SQL query tool (SELECT only).
- `src/tools/simulator.py` -- promo outcome simulator; fits elasticity,
  display lift and Ramadan lift from `promo.db` by a log-log regression
  (never from `truth.json`). Charges each retailer's display fee (from
  the `retailers` table) against promo spend and incremental profit.
  Also runs a Monte Carlo over the fitted elasticity's own standard
  error, for a P10-P90 profit range, a plain yes/no margin-floor check
  (gross margin here depends only on price and unit cost, so it cannot
  change with the redrawn elasticity) and the chance of making extra
  profit (`simulate_promo_distribution`).
- `src/tools/documents.py` -- writes a `.ics` promo calendar and a
  `.docx` plan; both require `approved=True`.
- `src/rag.py` -- hybrid BM25 + TF-IDF retrieval over `docs_kb/`.
- `docs_kb/` -- 8 short markdown policy/reference documents, each
  split into numbered sections for retrieval.
- `docs_kb_conflict/` -- one document that contradicts the discount
  limit in `docs_kb/`; used to test that it is *not* indexed by
  default (only via `build_index(extra_folder=...)`), and as the
  `add_conflicting_doc` fault.

Agents (mock LLM backend only):
- `src/llm.py` -- one `call(prompt, schema)` entry point; a scripted
  `MockBackend` and a `GeminiBackend` (unused in this layer's tests).
  Counts calls, retries rate limits with backoff, caps calls per run.
- `src/state.py` -- the shared state dict (goal, constraints, task
  graph, evidence, trace, ...) and `check_acyclic()`.
- `src/planner.py` -- extracts goal/constraints; the model chooses the
  task list at run time and may change it on the triggers listed in the
  file's docstring.
- `src/analyst.py` -- the model picks a tool and arguments for one task
  (or asks the Planner for information); code runs the tool.
- `src/critic.py` -- code checks (recomputed numbers, rules,
  constraints), then one model call on fit with the user's goal. Never
  sees the Analyst's reasoning.
- `src/tools/optimiser.py` -- chooses a portfolio of promos sharing one
  budget (at most one per product and retailer); reports the smallest
  relaxation if infeasible.
- `src/diagnose.py` -- pure-code failure classifier (TOOL_FAULT,
  PLAN_FAULT, MISSING_INFO, CONFLICT, INFEASIBLE). No LLM involved.
- `src/faults.py` -- injectable failures for tests and the CLI demo.
- `src/graph.py` -- the LangGraph loop wiring the above together, with
  `interrupt()` wherever a human is needed, and a checkpointer.
  Finished tasks and evidence are kept when the plan changes.
- `src/run.py` -- CLI demo:
  `python -m src.run --mock [--goal NAME] [--fault NAME]`.
- `tests/` -- pytest tests for every tool, every code check, and the
  full graph loop (normal run, missing info, each fault, critic
  rejection/escalation, user edit, infeasible goal, call cap, no
  document without approval).

## What the model decides and what code decides
Model-decided (one call each):
- reading the goal and constraints from the user's message;
- which tasks to run, how many, in what order and with which
  dependencies, and after a trigger whether to continue, add, drop,
  reorder or stop;
- the Analyst's tool and arguments (optimiser limits can only be made
  tighter than the user's);
- whether a plan that passed the code checks fits the user's goal.

Code-decided, which the model cannot change:
- the menu of task kinds (retrieve, query, simulate, optimise, compare,
  ask_user, review, finalise) and which agent owns each;
- when the Planner is consulted, and validation of its list (cycles,
  unknown dependencies, at most 12 tasks);
- all numbers, the portfolio search and the failure diagnosis;
- rules retrieved before a review, an approved review before finalise,
  human approval before files, the call cap (default 25);
- retry once, then a substitute (only `rag` has one: reading the
  documents directly), otherwise stop and tell the user;
- escalation after 3 rejections; a failed budget, margin or policy check
  cannot be overridden, only the constraint changed.

Limits:
- Tests and the demo use a scripted mock. They show that the loop runs
  whatever valid list it is given, not how well a real model plans. No
  real model has been run yet.
- Optimised promos all start on the requested date, and Ramadan is not
  applied from the date in the agent loop.
- Retailer terms documents are retrievable but not checked by code.

## Setup
```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run
```
python data/make_data.py              # builds data/promo.db and data/truth.json
pytest -q                             # runs the test suite
python -m src.run --mock              # one demo run, no fault, prints the trace
python -m src.run --mock --fault cut_budget   # same, with a fault injected
```
`--fault` also accepts `crash_tool_once`, `crash_tool_always`,
`add_conflicting_doc` and `drop_retailer` (see `src/faults.py`).

## Libraries used
- `numpy` -- synthetic data generation, log-log regression, Monte Carlo draws.
- `pandas` -- reading SQL query results.
- `scikit-learn` -- TF-IDF vectorizer and cosine similarity for RAG.
- `rank-bm25` -- BM25 keyword ranking for RAG.
- `python-docx` -- writing the `.docx` promo plan.
- `icalendar` -- writing the `.ics` promo calendar.
- `pytest` -- tests.
- `sqlite3` (Python standard library) -- the database itself.
- `langgraph` -- the Planner/Analyst/Critic loop, its interrupts and checkpointer.
- `pydantic` -- schemas for every structured LLM reply, validated in `src/llm.py`.
- `google-genai` -- the real Gemini backend in `src/llm.py` (not used by any test
  or by `src/run.py`, which only runs the mock backend).

Present in `requirements.txt` but not yet used by any layer: `python-dotenv`,
`streamlit`, `plotly`.

## Models used
No model is called anywhere in this repo's tests or in `src/run.py`: both run
on `src.llm.MockBackend`, a scripted stand-in, to keep this layer at zero real
API calls. `src/llm.py` also has a `GeminiBackend` (model name and API key read
from the environment) for a later layer that will call Gemini for real.

## AI assistance used
This repo (synthetic data generator, database tool, simulator, RAG, document
writers, docs_kb, the Planner/Analyst/Critic agents, the LangGraph loop,
diagnosis and fault injection, and all tests) was written by Claude
(Anthropic, Claude Sonnet models, including Claude Sonnet 5.5), acting as a coding agent under human direction,
across several automated sessions. No other AI assistance was used.
