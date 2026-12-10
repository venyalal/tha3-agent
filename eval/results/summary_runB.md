# Run B: openai/gpt-oss-120b

Runs saved: 27 of 60. Model calls counted on disk: 328 of 900.
Failed and crashed runs are included. Small sample (1 run per scenario and system): no significance claims beyond the intervals.

## Run B setup

See `eval/PLAN_RUN_B.md`, written before the run. Runs 1 and 2 remain the small-model result; run B also has newer system code, so the model is not the only difference.

Replies by model: {'openai/gpt-oss-120b': 112, 'openai/gpt-oss-20b': 79}. The 20b share is large because the free tier allows 8,000 tokens a minute per model, so run B is a mix of two models and not a clean 120b run. The share also differs between runs, which can favour or hurt a system.

Fixed during the run (Groq backend only): HTTP 400 replies for a refused tool call or unparseable output stopped a process as if the API had refused it. They now count as an ordinary bad reply. The stopped runs had no result and were redone. The organisation ID in saved error text is redacted.

A third fix: gpt-oss often put its values under a "properties" key, copying the prompt's schema, and the run failed on its first call. The backend now unwraps that. Failed runs that had received such a reply are kept in `eval/real_runB/set_aside/`, were rerun, and are not counted here. Rerunning only failed runs can only raise a score, and departs from the plan's "failed runs are not rerun".

Not fixed (found after the code freeze): in several single-agent runs gpt-oss replied in its own tool-call format (`name`, `arguments`) instead of the requested `action`, so the run failed on the schema. This counts against the single agent and says little about its planning.

## Pass rate

| system | passed | rate | 95% Wilson | crashed runs |
|---|---|---|---|---|
| fixed | 8/12 | 67% | 39%-86% | 0 |
| single | 2/7 | 29% | 8%-64% | 5 |
| full | 4/5 | 80% | 38%-96% | 0 |
| full_no_critic | 3/3 | 100% | 44%-100% | 1 |

## Pass or fail by scenario

| scenario | fixed | single | full | full_no_critic |
|---|---|---|---|---|
| normal_1 | pass | FAIL | pass | pass |
| normal_2 | pass | FAIL | FAIL | pass |
| normal_3 | FAIL | FAIL | pass | not run |
| missing_1 | FAIL | pass | pass | not run |
| missing_2 | pass | pass | pass | pass |
| change_budget | pass | FAIL | not run | not run |
| change_retailer | pass | FAIL | not run | not run |
| crash_once | pass | not run | not run | not run |
| crash_always | FAIL | not run | not run | not run |
| conflict_discount | FAIL | not run | not run | not run |
| conflict_margin | pass | not run | not run | not run |
| impossible | pass | not run | not run | not run |

## Why runs failed

| scenario | system | reasons, rules broken, errors |
|---|---|---|
| normal_1 | single | no plan was approved |
| normal_2 | single | no plan was approved; LLMError: reply did not match schema Reply: 1 validation error for Reply action   Field required [type=missing, input_value={'name': 'rag', 'argument...G promotions in UAE?']}}, input_type=dict]     For further information visit https://errors.pydantic.dev/2.14/v/missing |
| normal_2 | full | no plan was approved |
| normal_3 | fixed | product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| normal_3 | single | no plan was approved; LLMError: reply did not match schema Reply: 1 validation error for Reply action   Field required [type=missing, input_value={'name': 'database', 'arg...a Dune Hazelnut 100g'"}}, input_type=dict]     For further information visit https://errors.pydantic.dev/2.14/v/missing |
| missing_1 | fixed | product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop; retailer not allowed: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| change_budget | single | no plan was approved; LLMError: reply did not match schema Reply: 1 validation error for Reply action   Field required [type=missing, input_value={'name': 'rag', 'argument...for FMCG promotions?']}}, input_type=dict]     For further information visit https://errors.pydantic.dev/2.14/v/missing |
| change_retailer | single | no plan was approved; LLMError: reply did not match schema Reply: 1 validation error for Reply action   Field required [type=missing, input_value={'name': 'rag', 'argument...ct Cocoa Dune policy']}}, input_type=dict]     For further information visit https://errors.pydantic.dev/2.14/v/missing |
| crash_always | fixed | product not requested: Cocoa Dune Date & Almond Box 250g at Oasis Grocer; product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop; retailer not allowed: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| conflict_discount | fixed | product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop |

## Rules broken

| system | scenario | rule |
|---|---|---|
| fixed | normal_3 | product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| fixed | missing_1 | product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| fixed | missing_1 | retailer not allowed: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| fixed | crash_always | product not requested: Cocoa Dune Date & Almond Box 250g at Oasis Grocer |
| fixed | crash_always | product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| fixed | crash_always | retailer not allowed: Cocoa Dune Date & Almond Box 250g at Qwikstop |
| fixed | conflict_discount | product not requested: Cocoa Dune Date & Almond Box 250g at Qwikstop |

## Recovery after faults

Faults are the mid-run changes and tool crashes. Recovered means the fault was reached and the run still passed.

| system | scenario | fault reached | recovered |
|---|---|---|---|
| fixed | change_budget | yes | yes |
| fixed | change_retailer | yes | yes |
| fixed | crash_once | yes | yes |
| fixed | crash_always | yes | no |
| single | change_budget | no | no |
| single | change_retailer | no | no |

## Critic (full system only)

Wrong plan turned right after a rejection: 1. Right plan turned wrong: 0.

## Cost

Seconds include the waits between calls (shared with the other systems) and any retry backoff.

| system | calls | tokens | seconds |
|---|---|---|---|
| fixed | 19 | 24099 | 183.3 |
| single | 41 | 26779 | 766.6 |
| full | 44 | 58649 | 558.4 |
| full_no_critic | 70 | 98390 | 1026.7 |

**Run B is incomplete (27 of 60); rates for different systems cover different scenarios.**

## No-Critic ablation

Scenarios where both finished: 3 of 12.

| system | passed on those | calls | tokens |
|---|---|---|---|
| full | 2/3 | 28 | 37282 |
| full_no_critic | 3/3 | 70 | 98390 |

Scenarios with a different result: normal_2. One run each, so a difference can be chance.
