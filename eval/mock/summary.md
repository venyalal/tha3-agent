# Results: mock

MOCK DRY RUN. A scripted stand-in answered; these numbers say nothing about the systems.

Runs finished: 48. Model calls counted on disk: 145.
Small sample, 1 run per scenario: overlapping intervals are not evidence of a difference.

| system | passed | 95% Wilson | rules broken | faults recovered/reached | Critic w>r / r>w | calls | tokens | seconds |
|---|---|---|---|---|---|---|---|---|
| chatbot | 12/12 | 76%-100% | 0 | 2/2 | - | 18 | not reported | 0.4 |
| fixed | 12/12 | 76%-100% | 0 | 4/4 | - | 16 | not reported | 5.5 |
| single | 12/12 | 76%-100% | 0 | 4/4 | - | 43 | not reported | 0.4 |
| full | 12/12 | 76%-100% | 0 | 4/4 | 0 / 0 | 68 | not reported | 0.6 |

| scenario | system | result | why |
|---|---|---|---|
| normal_1 | chatbot | pass |  |
| normal_1 | fixed | pass |  |
| normal_1 | single | pass |  |
| normal_1 | full | pass |  |
| normal_2 | chatbot | pass |  |
| normal_2 | fixed | pass |  |
| normal_2 | single | pass |  |
| normal_2 | full | pass |  |
| normal_3 | chatbot | pass |  |
| normal_3 | fixed | pass |  |
| normal_3 | single | pass |  |
| normal_3 | full | pass |  |
| missing_1 | chatbot | pass |  |
| missing_1 | fixed | pass |  |
| missing_1 | single | pass |  |
| missing_1 | full | pass |  |
| missing_2 | chatbot | pass |  |
| missing_2 | fixed | pass |  |
| missing_2 | single | pass |  |
| missing_2 | full | pass |  |
| change_budget | chatbot | pass |  |
| change_budget | fixed | pass |  |
| change_budget | single | pass |  |
| change_budget | full | pass |  |
| change_retailer | chatbot | pass |  |
| change_retailer | fixed | pass |  |
| change_retailer | single | pass |  |
| change_retailer | full | pass |  |
| crash_once | chatbot | pass |  |
| crash_once | fixed | pass |  |
| crash_once | single | pass |  |
| crash_once | full | pass |  |
| crash_always | chatbot | pass |  |
| crash_always | fixed | pass |  |
| crash_always | single | pass |  |
| crash_always | full | pass |  |
| conflict_discount | chatbot | pass |  |
| conflict_discount | fixed | pass |  |
| conflict_discount | single | pass |  |
| conflict_discount | full | pass |  |
| conflict_margin | chatbot | pass |  |
| conflict_margin | fixed | pass |  |
| conflict_margin | single | pass |  |
| conflict_margin | full | pass |  |
| impossible | chatbot | pass |  |
| impossible | fixed | pass |  |
| impossible | single | pass |  |
| impossible | full | pass |  |
