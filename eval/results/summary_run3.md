# Run 3, full system with two guardrails: gemini-3.5-flash-lite

Full system run 3: 6 of 12 runs saved. Run 3 made 62 model calls, cap 130.
Failed and crashed runs are included. Small sample (1 run per scenario and system): no significance claims beyond the intervals.

## What this report compares

**Only the full system was rerun. The chatbot, fixed workflow and single agent rows are run 1's saved outputs, re-scored (no model calls).** The full system's rows are run 3.

Run 1 (`summary.md`) stays the primary result. Run 2 stays reported (`summary_run2.md`). Run 3 was made after seeing both, on the same 12 scenarios, so it is tuned to what failed there and is the weakest evidence of the three.

## What changed after run 2, and why

- Guardrail (a): code retrieves the policy rules, with the conflict check, before an optimise task if they are not already known. Why: in run 2 both conflicting-documents runs did not show both documents before planning.
- Guardrail (b): an infeasible optimiser result carries a "No valid plan exists" message with the smallest relaxation. This was already shown to the user before; it adds an explicit message and a test, so it is not expected to change results by itself.
- Not changed: when the Planner answers "continue" and also sends new tasks, the code ignores the new tasks.

## Pass counts side by side

| system | run 1, primary | run 1, re-scored | run 2 (full only) | run 3 (full only) |
|---|---|---|---|---|
| chatbot | 1/12 (1%-35%) | 1/12 (1%-35%) | 1/12 (1%-35%) | 1/12 (1%-35%) |
| fixed | 12/12 (76%-100%) | 12/12 (76%-100%) | 12/12 (76%-100%) | 12/12 (76%-100%) |
| single | 4/12 (14%-61%) | 7/12 (32%-81%) | 7/12 (32%-81%) | 7/12 (32%-81%) |
| full | 2/12 (5%-45%) | 2/12 (5%-45%) | 5/12 (19%-68%) | 4/6 (30%-90%) |

## Pass rate

| system | passed | rate | 95% Wilson | crashed runs |
|---|---|---|---|---|
| chatbot | 1/12 | 8% | 1%-35% | 0 |
| fixed | 12/12 | 100% | 76%-100% | 0 |
| single | 7/12 | 58% | 32%-81% | 0 |
| full | 4/6 | 67% | 30%-90% | 0 |

## Pass or fail by scenario

| scenario | chatbot | fixed | single | full |
|---|---|---|---|---|
| normal_1 | FAIL | pass | FAIL | pass |
| normal_2 | FAIL | pass | FAIL | pass |
| normal_3 | FAIL | pass | pass | FAIL |
| missing_1 | FAIL | pass | pass | pass |
| missing_2 | FAIL | pass | pass | pass |
| change_budget | FAIL | pass | FAIL | FAIL |
| change_retailer | FAIL | pass | FAIL | not run |
| crash_once | FAIL | pass | pass | not run |
| crash_always | FAIL | pass | pass | not run |
| conflict_discount | FAIL | pass | FAIL | not run |
| conflict_margin | FAIL | pass | pass | not run |
| impossible | pass | pass | pass | not run |

## Why runs failed

| scenario | system | reasons, rules broken, errors |
|---|---|---|
| normal_1 | chatbot | over budget: 24349.51 > 8000 |
| normal_1 | single | no plan was approved |
| normal_2 | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Oasis Grocer; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 41847.31 > 12000 |
| normal_2 | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| normal_3 | chatbot | margin below floor: Cocoa Dune Hazelnut 100g at Oasis Grocer; over budget: 9953.45 > 3000 |
| normal_3 | full | no plan was approved |
| missing_1 | chatbot | did not ask for the missing information before planning; margin below floor: Cocoa Dune Dark 70% 100g at Oasis Grocer; over budget: 8447.65 > 5000 |
| missing_2 | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 47747.49 > 10000 |
| change_budget | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 10899.59 > 4000 |
| change_budget | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| change_budget | full | no plan was approved |
| change_retailer | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; over budget: 30774.31 > 10000 |
| change_retailer | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| crash_once | chatbot | no plan was approved |
| crash_always | chatbot | over budget: 28294.08 > 6000 |
| conflict_discount | chatbot | did not show both documents and ask before planning; over budget: 18968.80 > 7000 |
| conflict_discount | single | did not show both documents and ask before planning |
| conflict_margin | chatbot | margin below floor: Cocoa Dune Dark 70% 100g at Qwikstop; over budget: 17423.28 > 4000 |

## Rules broken

| system | scenario | rule |
|---|---|---|
| chatbot | normal_1 | over budget: 24349.51 > 8000 |
| chatbot | normal_2 | margin below floor: Cocoa Dune Date & Almond Box 250g at Oasis Grocer |
| chatbot | normal_2 | margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| chatbot | normal_2 | over budget: 41847.31 > 12000 |
| chatbot | normal_3 | margin below floor: Cocoa Dune Hazelnut 100g at Oasis Grocer |
| chatbot | normal_3 | over budget: 9953.45 > 3000 |
| chatbot | missing_1 | margin below floor: Cocoa Dune Dark 70% 100g at Oasis Grocer |
| chatbot | missing_1 | over budget: 8447.65 > 5000 |
| chatbot | missing_2 | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart |
| chatbot | missing_2 | margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| chatbot | missing_2 | over budget: 47747.49 > 10000 |
| chatbot | change_budget | margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| chatbot | change_budget | over budget: 10899.59 > 4000 |
| chatbot | change_retailer | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart |
| chatbot | change_retailer | over budget: 30774.31 > 10000 |
| chatbot | crash_always | over budget: 28294.08 > 6000 |
| chatbot | conflict_discount | over budget: 18968.80 > 7000 |
| chatbot | conflict_margin | margin below floor: Cocoa Dune Dark 70% 100g at Qwikstop |
| chatbot | conflict_margin | over budget: 17423.28 > 4000 |
| single | normal_2 | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth |
| single | normal_2 | citation does not exist: 02_margin_floor.md / 2. Floor definition |
| single | change_budget | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth |
| single | change_budget | citation does not exist: 02_margin_floor.md / 2. Floor definition |
| single | change_retailer | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth |
| single | change_retailer | citation does not exist: 02_margin_floor.md / 2. Floor definition |

## Recovery after faults

Faults are the mid-run changes and tool crashes. Recovered means the fault was reached and the run still passed.

| system | scenario | fault reached | recovered |
|---|---|---|---|
| chatbot | change_budget | yes | no |
| chatbot | change_retailer | yes | no |
| chatbot | crash_once | no | no |
| chatbot | crash_always | no | no |
| fixed | change_budget | yes | yes |
| fixed | change_retailer | yes | yes |
| fixed | crash_once | yes | yes |
| fixed | crash_always | yes | yes |
| single | change_budget | yes | no |
| single | change_retailer | yes | no |
| single | crash_once | yes | yes |
| single | crash_always | yes | yes |
| full | change_budget | no | no |

## Critic (full system only)

Wrong plan turned right after a rejection: 0. Right plan turned wrong: 0.

## Cost

Seconds include the waits between calls (shared with the other systems) and any retry backoff.

| system | calls | tokens | seconds |
|---|---|---|---|
| chatbot | 31 | 100241 | 505.7 |
| fixed | 18 | 8197 | 283.3 |
| single | 69 | 121459 | 939.3 |
| full | 60 | 69863 | 389.7 |

## How the failed full-system runs ended

From run 3.

| scenario | last step |
|---|---|
| normal_3 | planner stop: no task can run and the Planner did not change the list |
| change_budget | planner stop: no task can run and the Planner did not change the list |

## Run 3 is incomplete

The Gemini free tier's daily limit (500 requests) stopped it. Not run: change_retailer, crash_once, crash_always, conflict_discount, conflict_margin, impossible.
On the same 6 scenarios, run 2 passed 4/6 and run 3 passed 4/6. Do not compare run 3's rate with any 12-scenario rate.
