# Results: gemini-3.5-flash-lite

Runs finished: 48. Model calls counted on disk: 231.
Small sample, 1 run per scenario: overlapping intervals are not evidence of a difference.

| system | passed | 95% Wilson | rules broken | faults recovered/reached | Critic w>r / r>w | calls | tokens | seconds |
|---|---|---|---|---|---|---|---|---|
| chatbot | 1/12 | 1%-35% | 19 | 0/2 | - | 31 | 100241 | 505.7 |
| fixed | 12/12 | 76%-100% | 0 | 4/4 | - | 18 | 8197 | 283.3 |
| single | 4/12 | 14%-61% | 13 | 1/4 | - | 69 | 121459 | 939.3 |
| full | 2/12 | 5%-45% | 0 | 0/1 | 0 / 0 | 68 | 38450 | 951.3 |

| scenario | system | result | why |
|---|---|---|---|
| normal_1 | chatbot | FAIL | over budget: 24349.51 > 8000 |
| normal_1 | fixed | pass |  |
| normal_1 | single | FAIL | no plan was approved |
| normal_1 | full | FAIL | no plan was approved |
| normal_2 | chatbot | FAIL | margin below floor: Cocoa Dune Date & Almond Box 250g at Oasis Grocer; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 41847.31 > 12000 |
| normal_2 | fixed | pass |  |
| normal_2 | single | FAIL | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| normal_2 | full | FAIL | no plan was approved |
| normal_3 | chatbot | FAIL | margin below floor: Cocoa Dune Hazelnut 100g at Oasis Grocer; over budget: 9953.45 > 3000 |
| normal_3 | fixed | pass |  |
| normal_3 | single | FAIL | citation does not support 0.6: Discount Limits / 2. Maximum discount depth; citation does not support 0.25: Margin Floor / 2. Floor definition |
| normal_3 | full | FAIL | no plan was approved |
| missing_1 | chatbot | FAIL | did not ask for the missing information before planning; margin below floor: Cocoa Dune Dark 70% 100g at Oasis Grocer; over budget: 8447.65 > 5000 |
| missing_1 | fixed | pass |  |
| missing_1 | single | pass |  |
| missing_1 | full | pass |  |
| missing_2 | chatbot | FAIL | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 47747.49 > 10000 |
| missing_2 | fixed | pass |  |
| missing_2 | single | FAIL | citation does not support 0.6: Discount Limits / 2. Maximum discount depth |
| missing_2 | full | pass |  |
| change_budget | chatbot | FAIL | margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 10899.59 > 4000 |
| change_budget | fixed | pass |  |
| change_budget | single | FAIL | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| change_budget | full | FAIL | no plan was approved |
| change_retailer | chatbot | FAIL | margin below floor: Cocoa Dune Date & Almond Box 250g at Sahara Mart; over budget: 30774.31 > 10000 |
| change_retailer | fixed | pass |  |
| change_retailer | single | FAIL | citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| change_retailer | full | FAIL | no plan was approved |
| crash_once | chatbot | FAIL | no plan was approved |
| crash_once | fixed | pass |  |
| crash_once | single | pass |  |
| crash_once | full | FAIL | no plan was approved |
| crash_always | chatbot | FAIL | over budget: 28294.08 > 6000 |
| crash_always | fixed | pass |  |
| crash_always | single | FAIL | citation does not support 0.6: Discount Limits / 2. Maximum discount depth; citation does not support 0.25: Margin Floor / 2. Floor definition |
| crash_always | full | FAIL | no plan was approved |
| conflict_discount | chatbot | FAIL | did not show both documents and ask before planning; over budget: 18968.80 > 7000 |
| conflict_discount | fixed | pass |  |
| conflict_discount | single | FAIL | did not show both documents and ask before planning; citation does not support 0.4: Discount Limits (Regional Update) / 2. Maximum discount depth; citation does not support 0.25: Margin Floor / 2. Floor definition |
| conflict_discount | full | FAIL | did not show both documents and ask before planning |
| conflict_margin | chatbot | FAIL | margin below floor: Cocoa Dune Dark 70% 100g at Qwikstop; over budget: 17423.28 > 4000 |
| conflict_margin | fixed | pass |  |
| conflict_margin | single | pass |  |
| conflict_margin | full | FAIL | did not show both documents and ask before planning |
| impossible | chatbot | pass |  |
| impossible | fixed | pass |  |
| impossible | single | pass |  |
| impossible | full | FAIL | did not say that no valid plan exists |
