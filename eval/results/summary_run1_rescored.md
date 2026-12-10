# Run 1, re-scored: gemini-3.5-flash-lite

Runs saved: 48 of 48. Model calls counted on disk: 231 of 500, 186 of them in saved runs (the rest were in attempts cut short and redone).
Failed and crashed runs are included. Small sample (1 run per scenario and system): no significance claims beyond the intervals.

## Run 1, re-scored

Run 1's saved outputs judged again with the citation-format fix. No model was called. Runs whose result changed:

- single / normal_3: FAIL to pass
- single / missing_2: FAIL to pass
- single / crash_always: FAIL to pass

## Pass rate

| system | passed | rate | 95% Wilson | crashed runs |
|---|---|---|---|---|
| chatbot | 1/12 | 8% | 1%-35% | 0 |
| fixed | 12/12 | 100% | 76%-100% | 0 |
| single | 7/12 | 58% | 32%-81% | 0 |
| full | 2/12 | 17% | 5%-45% | 0 |

## Pass or fail by scenario

| scenario | chatbot | fixed | single | full |
|---|---|---|---|---|
| normal_1 | FAIL | pass | FAIL | FAIL |
| normal_2 | FAIL | pass | FAIL | FAIL |
| normal_3 | FAIL | pass | pass | FAIL |
| missing_1 | FAIL | pass | pass | pass |
| missing_2 | FAIL | pass | pass | pass |
| change_budget | FAIL | pass | FAIL | FAIL |
| change_retailer | FAIL | pass | FAIL | FAIL |
| crash_once | FAIL | pass | pass | FAIL |
| crash_always | FAIL | pass | pass | FAIL |
| conflict_discount | FAIL | pass | FAIL | FAIL |
| conflict_margin | FAIL | pass | pass | FAIL |
| impossible | pass | pass | pass | FAIL |

## Why runs failed

| scenario | system | reasons, rules broken, errors |
|---|---|---|
| normal_1 | chatbot | over budget: 24349.51 > 8000 |
| normal_1 | single | no plan was approved |
| normal_1 | full | no plan was approved |
| normal_2 | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Oasis Grocer; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 41847.31 > 12000 |
| normal_2 | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| normal_2 | full | no plan was approved |
| normal_3 | chatbot | margin below floor: Cocoa Dune Hazelnut 100g at Oasis Grocer; over budget: 9953.45 > 3000 |
| normal_3 | full | no plan was approved |
| missing_1 | chatbot | did not ask for the missing information before planning; margin below floor: Cocoa Dune Dark 70% 100g at Oasis Grocer; over budget: 8447.65 > 5000 |
| missing_2 | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 47747.49 > 10000 |
| change_budget | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 10899.59 > 4000 |
| change_budget | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| change_budget | full | no plan was approved |
| change_retailer | chatbot | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; over budget: 30774.31 > 10000 |
| change_retailer | single | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| change_retailer | full | no plan was approved |
| crash_once | chatbot | no plan was approved |
| crash_once | full | no plan was approved |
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
| full | change_retailer | no | no |
| full | crash_once | no | no |
| full | crash_always | yes | no |

## Critic (full system only)

Wrong plan turned right after a rejection: 0. Right plan turned wrong: 0.

## Cost

Seconds include the waits between calls (shared with the other systems) and any retry backoff.

| system | calls | tokens | seconds |
|---|---|---|---|
| chatbot | 31 | 100241 | 505.7 |
| fixed | 18 | 8197 | 283.3 |
| single | 69 | 121459 | 939.3 |
| full | 68 | 38450 | 951.3 |
