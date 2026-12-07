# CLAUDE.md

THA-3 for BITS F471: an agentic FMCG promo planner.

## What the project is
- Three agents: Planner, Analyst and Critic.
- RAG over a small document set, with citations in every answer that uses it.
- Tools: a promo simulator, a SQLite database, and calendar/document tools (icalendar, python-docx).
- A dynamic task graph (LangGraph): the Planner decides the steps at run time.
- Failure diagnosis by code checks (plain Python assertions on outputs), not by asking an LLM.
- Human approval before any plan is finalised.
- A "break it" panel in the Streamlit app, where the user injects bad inputs and sees how the system fails.
- Evaluation against two baselines: a plain chatbot and a fixed workflow.

## Rules
- Synthetic data only. Nothing from Mondelez, no real company data.
- Never invent results. Every number in a report, README or STATUS must be computed from files or a run.
- The README must list all libraries, all models, and all AI assistance used.
- Keep code simple and readable. The author must be able to explain every file in a viva. Prefer short functions, plain names, few abstractions.
- Secrets: GEMINI_API_KEY lives only in .env (never committed, never read or edited by the bridge session). The app may load it with python-dotenv.
- Add tests with pytest for every tool and every code check.
- Keep API calls low; use a mock backend for tests.
