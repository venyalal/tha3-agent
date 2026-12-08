# THA-3: Agentic FMCG Promo Planner (BITS F471)

A synthetic promo-planning assistant for an invented chocolate brand,
"Cocoa Dune", sold through three invented UAE retailers. This repo
currently contains the **foundation layer only**: synthetic data, a
promo simulator, a read-only database tool, a RAG knowledge base, and
calendar/document writers. No agents and no UI yet; this layer makes
zero API calls.

All data, brands, retailers and figures are synthetic/invented. No
Mondelez or other real company data is used anywhere in this project.

## Layout
- `data/make_data.py` -- generates `data/promo.db` (SQLite) and
  `data/truth.json` (the elasticities/lifts used to generate the data;
  the app code never reads this file).
- `src/tools/database.py` -- read-only SQL query tool (SELECT only).
- `src/tools/simulator.py` -- promo outcome simulator; fits elasticity
  from `promo.db` by a log-log regression (never from `truth.json`).
- `src/tools/documents.py` -- writes a `.ics` promo calendar and a
  `.docx` plan; both require `approved=True`.
- `src/rag.py` -- hybrid BM25 + TF-IDF retrieval over `docs_kb/`.
- `docs_kb/` -- 8 short markdown policy/reference documents, each
  split into numbered sections for retrieval.
- `docs_kb_conflict/` -- one document that contradicts the discount
  limit in `docs_kb/`; used to test that it is *not* indexed by
  default (only via `build_index(extra_folder=...)`).
- `tests/` -- pytest tests for every tool and every code check above.

## Setup
```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run
```
python data/make_data.py   # builds data/promo.db and data/truth.json
pytest -q                  # runs the test suite
```

## Libraries used (this layer)
- `numpy` -- synthetic data generation, log-log regression (least squares).
- `pandas` -- reading SQL query results.
- `scikit-learn` -- TF-IDF vectorizer and cosine similarity for RAG.
- `rank-bm25` -- BM25 keyword ranking for RAG.
- `python-docx` -- writing the `.docx` promo plan.
- `icalendar` -- writing the `.ics` promo calendar.
- `pytest` -- tests.
- `sqlite3` (Python standard library) -- the database itself.

Not yet used in this layer (present in `requirements.txt` for later
layers): `langgraph`, `google-genai`, `python-dotenv`, `streamlit`,
`pydantic`, `plotly`.

## Models used
None. This foundation layer makes zero API calls and uses no LLM.
Later layers (Planner/Analyst/Critic agents) are intended to call a
Gemini model via `google-genai`, loaded from `.env` with
`python-dotenv`.

## AI assistance used
This foundation layer (synthetic data generator, database tool,
simulator, RAG, document writers, docs_kb, and tests) was written by
Claude (Anthropic, Claude Sonnet 5), acting as a coding agent under
human direction, in a single automated session. No other AI assistance
was used.
