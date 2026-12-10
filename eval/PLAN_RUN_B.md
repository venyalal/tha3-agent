# Run B plan (written before any run B call)

Runs 1 and 2 (and the partial run 3) stay reported as the small-model result
(`gemini-3.5-flash-lite`). Run 1 remains the primary result of the locked plan.
Run B is a new, separate evaluation, made after seeing those results.

- Scenarios: the 12 locked ones in `scenarios.json`, unchanged.
- Pass rule: `pass_rule.py` as it stands (the locked rule plus the one citation
  number-format fix made before run 2).
- Systems: chatbot, fixed, single, full, full_no_critic (the full system with
  the Critic node skipped). 1 run each, 60 runs.
- Model: Groq `openai/gpt-oss-120b` for all systems. If it is rate limited the
  call may fall back to `openai/gpt-oss-20b`; every raw output records which
  model answered, and the summary counts the fallbacks.
- Code: the system code as merged before the run, which differs from runs 1-3
  (new guardrails, dense retrieval, exact optimiser, holiday tool). Differences
  from run 1 therefore cannot be put down to the model alone.
- Cap: 900 model calls, retries by the runner included, counted on disk. Extra
  HTTP requests refused with 429 inside the backend are not counted.
- Failed runs stay and are not rerun. A run cut short by the cap or a free-tier
  limit is not a result. If the limit stops run B, what finished is reported as
  partial.
- Reporting: pass counts with 95% Wilson intervals, no significance claims.
