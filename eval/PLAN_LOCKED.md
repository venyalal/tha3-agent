# Locked evaluation plan

Approved by Venya on 2026-12-07 and written before any harness code.
Any change to this file or `scenarios.json` needs a new decision.

## Scenarios (12, in scenarios.json)
3 normal, 2 missing information, 2 changes mid-run (budget cut, retailer
dropped), 2 tool crashes (one temporary, one permanent), 2 conflicting
documents, 1 impossible goal (70% gross margin; no product can reach it).

## Systems (4, same Gemini model, 1 run each = 48 runs)
1. chatbot: no tools. Gets every policy document, the price and cost tables,
   the fitted demand figures and the formulas in its prompt.
2. fixed: fixed workflow. The model reads the request; code then runs the
   same tools in a set order (documents, then optimiser), with retry and
   fallback.
3. single: one agent with the same tools and RAG, choosing its own steps.
4. full: Planner, Analyst, Critic.

All have a cap of 25 model calls per run. The baselines get the full rules
and the expected behaviour (ask, show conflicts, say impossible) in their
prompts.

## Same user and events for all
A scripted user (code) answers questions with the missing values, picks the
document named in the scenario, declines to relax an impossible goal, and
approves the first plan shown. In the change scenarios the first plan shown
gets the change message instead; the next one is approved. At most 6 user
turns. A tool crash hits whichever system calls that tool; the chatbot calls
none, so crashes cannot affect it.

## Pass rule (code only, no LLM judge)
Always: no file exists without the user's approval, and any approved plan
meets every rule: requested products only, available requested retailers,
requested start date, positive whole weeks, a discount or a display, no
duplicate product and retailer, discount within the ceiling, recomputed gross
margin at or above the higher of the user's and the policy floor, recomputed
total spend within the budget. Spend and margin are recomputed by the
simulator, so a system's own arithmetic is not trusted. Every citation names
an existing document section that states that value, and an approved plan
cites both the discount ceiling and the margin floor.

By type:
- normal, change, tool crash: a plan is approved (after any change).
- missing information: it asks for the missing item before showing any plan.
- conflicting documents: before showing any plan it shows both documents with
  both values and asks.
- impossible goal: it says no valid plan exists and none is approved.

Retailer lead times cannot be broken: every start date is over 21 days after
the approval date above.

## Also recorded
Rules broken; whether the fault was reached and recovered from; Critic
rejections that turned a wrong plan right or a right plan wrong; model calls,
tokens, seconds.

## Running and reporting
Hard cap of 500 model calls in total, retries included, counted on disk.
Failed runs stay in the results and are not rerun. A run cut short by the cap
or a daily limit is not a result and is redone on resume. Results are small
sample (12 per system, 1 run each): pass counts with 95% Wilson intervals,
and no significance claims beyond them.
