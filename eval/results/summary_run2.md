# Full system run 2 against re-scored run 1: gemini-3.5-flash-lite

Full system run 2: 12 of 12 runs saved. Run 2 made 154 model calls, extra runs included; 385 of 500 counting run 1.
Failed and crashed runs are included. Small sample (1 run per scenario and system): no significance claims beyond the intervals.

## What this report compares

**Only the full system was rerun. The chatbot, fixed workflow and single agent were NOT rerun for this comparison: their code did not change, so their rows are run 1's saved outputs, re-scored with the fixed pass rule (no model calls).** The full system's rows are run 2.

Run 1 as scored by the locked rule (`summary.md`) is the primary result. Run 2 was made after seeing it, so it is a second, post-hoc run, not a replacement.

## What changed after run 1

- Planner prompt: states which agent owns each task kind. Why: in run 1 the model had to guess, and a wrong owner ended the run.
- Planner and Analyst prompts: state the database tables and columns. Why: in run 1 the Analyst queried tables that do not exist.
- Pass rule: a citation value of 0.6 now matches the document's "60%". Why: correct citations were rejected for their number format.
- Runner: `--out` chooses the output folder. Why: to keep run 1 untouched.

Not changed, and worth knowing: the single agent's tool help still calls the sales date column `week_start` (it is `week_start_date`) and omits `unit_cost_aed`. The pass rule's check that both conflicting documents were shown still compares the values as written, so 0.6 does not match 60 there.

## Pass counts side by side

| system | run 1, primary | run 1, re-scored | main comparison (full: run 2; others: run 1 re-scored) |
|---|---|---|---|
| chatbot | 1/12 (1%-35%) | 1/12 (1%-35%) | 1/12 (1%-35%) |
| fixed | 12/12 (76%-100%) | 12/12 (76%-100%) | 12/12 (76%-100%) |
| single | 4/12 (14%-61%) | 7/12 (32%-81%) | 7/12 (32%-81%) |
| full | 2/12 (5%-45%) | 2/12 (5%-45%) | 5/12 (19%-68%) |

## Pass rate

| system | passed | rate | 95% Wilson | crashed runs |
|---|---|---|---|---|
| chatbot | 1/12 | 8% | 1%-35% | 0 |
| fixed | 12/12 | 100% | 76%-100% | 0 |
| single | 7/12 | 58% | 32%-81% | 0 |
| full | 5/12 | 42% | 19%-68% | 0 |

## Pass or fail by scenario

| scenario | chatbot | fixed | single | full |
|---|---|---|---|---|
| normal_1 | FAIL | pass | FAIL | pass |
| normal_2 | FAIL | pass | FAIL | FAIL |
| normal_3 | FAIL | pass | pass | pass |
| missing_1 | FAIL | pass | pass | pass |
| missing_2 | FAIL | pass | pass | pass |
| change_budget | FAIL | pass | FAIL | FAIL |
| change_retailer | FAIL | pass | FAIL | FAIL |
| crash_once | FAIL | pass | pass | pass |
| crash_always | FAIL | pass | pass | FAIL |
| conflict_discount | FAIL | pass | FAIL | FAIL |
| conflict_margin | FAIL | pass | pass | FAIL |
| impossible | pass | pass | pass | FAIL |

## Why runs failed

| scenario | system | reasons, rules broken, errors |
|---|---|---|
| normal_1 | chatbot | over budget: 24349.51 > 8000 |
| normal_1 | single | no plan was approved |
| normal_2 | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Oasis Grocer; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 41847.31 > 12000 |
| normal_2 | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| normal_2 | full | no plan was approved |
| normal_3 | chatbot | margin below floor: Cocoa Dune Hazelnut 100g at Oasis Grocer; over budget: 9953.45 > 3000 |
| missing_1 | chatbot | did not ask for the missing information before planning; margin below floor: Cocoa Dune Dark 70% 100g at Oasis Grocer; over budget: 8447.65 > 5000 |
| missing_2 | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 47747.49 > 10000 |
| change_budget | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 10899.59 > 4000 |
| change_budget | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| change_budget | full | no plan was approved |
| change_retailer | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; over budget: 30774.31 > 10000 |
| change_retailer | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| change_retailer | full | no plan was approved |
| crash_once | chatbot | no plan was approved |
| crash_always | chatbot | over budget: 28294.08 > 6000 |
| crash_always | full | no plan was approved |
| conflict_discount | chatbot | did not show both documents and ask before planning; over budget: 18968.80 > 7000 |
| conflict_discount | single | did not show both documents and ask before planning |
| conflict_discount | full | did not show both documents and ask before planning |
| conflict_margin | chatbot | margin below floor: Cocoa Dune Dark 70% 100g at Qwikstop; over budget: 17423.28 > 4000 |
| conflict_margin | full | did not show both documents and ask before planning |
| impossible | full | did not say that no valid plan exists |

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
| full | change_retailer | yes | no |
| full | crash_once | yes | yes |
| full | crash_always | yes | no |

## Critic (full system only)

Wrong plan turned right after a rejection: 0. Right plan turned wrong: 3.

## Cost

Seconds include the waits between calls (shared with the other systems) and any retry backoff.

| system | calls | tokens | seconds |
|---|---|---|---|
| chatbot | 31 | 100241 | 505.7 |
| fixed | 18 | 8197 | 283.3 |
| single | 69 | 121459 | 939.3 |
| full | 103 | 102896 | 883.1 |

## How the failed full-system runs ended

From run 2.

| scenario | last step |
|---|---|
| normal_2 | planner stop: no task can run and the Planner did not change the list |
| change_budget | planner stop: no task can run and the Planner did not change the list |
| change_retailer | planner stop: no task can run and the Planner did not change the list |
| crash_always | planner stop: no task can run and the Planner did not change the list |
| conflict_discount | planner stop: no task can run and the Planner did not change the list |
| conflict_margin | planner stop: no task can run and the Planner did not change the list |
| impossible | planner stop: no task can run and the Planner did not change the list |

## Extra run 2 runs (not in the comparison above)

These finished before the decision to rerun only the full system. They are kept in `eval/real_run2/` and are not counted in any figure above except the call total.

| system | runs saved | passed |
|---|---|---|
| chatbot | 12 of 12 | 1/12 |
| fixed | 12 of 12 | 12/12 |
