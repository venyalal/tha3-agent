# THA-3: Agentic FMCG promo planner (BITS F471)

A promo planner for an invented chocolate brand, "Cocoa Dune", sold through
three invented UAE retailers. A Planner, an Analyst and a Critic work as a
LangGraph loop, stop for human decisions, and are shown in a Streamlit app.

All data, brands, retailers and figures are synthetic. No Mondelez or other
real company data is used.

## Setup
```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python data/make_data.py
```

## Run
```
.venv/bin/streamlit run app.py                 # the app
.venv/bin/python -m pytest -q                  # the tests (mock model only)
.venv/bin/python -m src.run --mock             # command line demo, prints the trace
.venv/bin/python -m src.run --mock --fault cut_budget
```
`--fault` accepts `cut_budget`, `crash_tool_once`, `crash_tool_always`,
`add_conflicting_doc` and `drop_retailer`.

## The app
- Left: chat. State a goal or pick one of three examples. Follow-up questions
  about the rules, spend, profit or the Critic's verdict are answered by code
  from the current run, with no model call. A message that states a new budget,
  retailer, start date or margin floor, without a question mark, edits the plan.
- Centre: the task graph with status colours and the plan version, then the
  plan card with products, retailers, dates, discount, spend, the P10 to P90
  range of extra profit, the margin floor chance and the cited sections.
  Approve, Edit and Reject are below it. The `.ics` and `.docx` downloads appear
  only after approval.
- Right: the agent trace in sentences.
- Sidebar: the model switch (Mock by default) and the break-it panel. Each
  button reruns the last goal with one fault and shows the diagnosis and the
  plan before and after. The budget cut halves the previous spend, and the
  dropped retailer is the first one in the previous plan.

To use Gemini, copy `.env.example` to `.env`, fill in the key and choose
"Gemini" in the sidebar. This makes real API calls.

## Evaluation

The scenarios, systems and pass rule are fixed in `eval/PLAN_LOCKED.md`.

```
.venv/bin/python -m eval.runner           # mock dry run, writes eval/mock/
.venv/bin/python -m eval.runner --real    # Gemini, writes eval/real/ (500 calls at most)
```

Run the same command again after a stop: finished runs are skipped and the
call count carries on. Mock results only show that the harness runs.

## Layout
- `app.py`: the Streamlit screen.
- `src/session.py`: one run as the app sees it.
- `src/view.py`: task graph, trace sentences, plan details, follow-up answers.
- `src/app_mock.py`: the mock model for typed messages.
- `src/graph.py`: the LangGraph loop, its human interrupts and checkpointer.
- `src/planner.py`, `src/analyst.py`, `src/critic.py`: the three agents.
- `src/tool_calls.py`: pydantic checks on tool names, arguments and outputs.
- `src/diagnose.py`: failure classification in plain code (TOOL_FAULT,
  PLAN_FAULT, MISSING_INFO, CONFLICT, INFEASIBLE).
- `src/faults.py`: the injectable failures.
- `src/llm.py`, `src/schemas.py`, `src/state.py`: model backends, reply
  schemas and shared state.
- `src/run.py`: the command line demo.
- `src/rag.py`: BM25 and dense retrieval (fused by reciprocal rank) over `docs_kb/`.
- `src/tools/`: read-only database query, promo simulator, optimiser, and
  calendar and document writers.
- `data/make_data.py`: generates `data/promo.db` and `data/truth.json`. The
  app never reads `truth.json`.
- `docs_kb/`: 8 policy and reference documents. `docs_kb_conflict/` holds one
  that contradicts the discount limit and is indexed only by that fault.
- `tests/`: pytest tests.

The simulator fits price elasticity, display lift and Ramadan lift from the
database by a log-log regression, charges display fees, and draws the
elasticity from its standard error to get the profit range.

## What the model decides and what code decides
Model:
- reading the goal and constraints from the message;
- which tasks to run, in what order, and whether to change them after a trigger;
- the Analyst's tool and arguments (optimiser limits can only be tightened);
- whether a plan that passed the code checks fits the goal. The Critic sees the
  goal, the retrieved rules and recomputed numbers, never the Analyst's
  reasoning.

Code:
- the menu of task kinds and their owners, and validation of the task list
  (no cycles, no unknown dependencies, at most 12 tasks);
- validation of every tool call. A malformed call is diagnosed and not run;
- all numbers, the portfolio search and the failure diagnosis;
- rules retrieved before a review, an approved review before finalising, human
  approval before files, and at most 25 model calls per run;
- retry once, then a substitute (only `rag` has one), otherwise stop;
- escalation after 3 rejections. A failed budget, margin or policy check cannot
  be overridden.

## Limits
- Tests, the demo and Mock mode use a scripted model. Its task lists are written
  by hand and it reads messages with regular expressions. It shows how the loop
  behaves, not how well a real model plans. Gemini has not been run.
- Optimised promos all start on the requested date, and the agent loop does not
  apply Ramadan from the date.
- Retailer terms documents can be retrieved but are not checked by code.
- Gross margin depends only on price and unit cost, so the margin floor chance
  is always 0% or 100%.

## Libraries used
- `streamlit`: the app, and its test runner.
- `langgraph`: the agent loop, interrupts and checkpointer.
- `pydantic`: schemas for model replies and tool calls.
- `google-genai`: the Gemini backend.
- `python-dotenv`: loads the API key when Gemini is chosen.
- `numpy`: synthetic data, regression and Monte Carlo draws.
- `pandas`: SQL query results.
- `scikit-learn`: TF-IDF, used by the not-found check.
- `fastembed`: dense embeddings for retrieval.
- `httpx`: calls to Groq.
- `matplotlib`: the real-data figure.
- `rank-bm25`: BM25 for retrieval.
- `python-docx`: the `.docx` plan.
- `icalendar`: the `.ics` calendar.
- `pytest`: tests.
- `sqlite3` (standard library): the database.

`plotly` is in `requirements.txt` but is not used.

## Models used
- Gemini, through `google-genai` (runs 1 to 3 used `gemini-3.5-flash-lite`).
  The model name is read from `GEMINI_MODEL`.
- With `LLM_PROVIDER=groq`: `openai/gpt-oss-120b` on Groq, falling back to
  `openai/gpt-oss-20b` when rate limited.
- `BAAI/bge-small-en-v1.5`, run locally on CPU through `fastembed`, for retrieval.

The tests call none of them over the network.

## Real data check
`realdata/` fits the log-log demand model to the cookies category of Dominick's
Finer Foods scanner data (James M. Kilts Center for Marketing, University of
Chicago Booth School of Business; academic research use only). The raw data is
not in this repository. The planner itself uses only synthetic data.

## Data
All data and documents are synthetic. The sales data comes from
`data/make_data.py`.
