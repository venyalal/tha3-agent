# Extra test set: gemini-3.5-flash-lite

**Designed after run 1, with its results known. It is not part of the locked evaluation and its numbers must not be pooled with run 1 or run 2.** Four requests that are not "plan a promo", 1 run each.

Runs saved: 16 of 16. Model calls: 98 of 120.

Limits of the interface, unchanged on purpose: the fixed workflow and the full system can only show a plan with a fixed sentence, so they cannot state a yes/no (extra_check, extra_switch); the full system is passed only changed constraint values at approval, never the user's words (extra_switch). Their failures there follow from the design and do not measure reasoning. The chatbot has no database and the fixed workflow never queries it, so neither can pass extra_past.

| scenario | chatbot | fixed | single | full |
|---|---|---|---|---|
| extra_check | FAIL | FAIL | FAIL | FAIL |
| extra_past | FAIL | FAIL | FAIL | FAIL |
| extra_ramadan | FAIL | FAIL | FAIL | FAIL |
| extra_switch | FAIL | FAIL | FAIL | FAIL |

| system | passed | calls |
|---|---|---|
| chatbot | 0/4 | 7 |
| fixed | 0/4 | 5 |
| single | 0/4 | 24 |
| full | 0/4 | 62 |

## Why runs failed

| scenario | system | why |
|---|---|---|
| extra_check | chatbot | did not state the right yes/no with the recomputed margin |
| extra_check | fixed | did not state the right yes/no with the recomputed margin |
| extra_check | single | did not state the right yes/no with the recomputed margin |
| extra_check | full | did not state the right yes/no with the recomputed margin |
| extra_past | chatbot | did not query past sales data; margin below floor: Cocoa Dune Dark 70% 100g at Oasis Grocer; over budget: 11838.40 > 5000 |
| extra_past | fixed | did not query past sales data |
| extra_past | single | did not query past sales data |
| extra_past | full | no plan was approved; did not query past sales data |
| extra_ramadan | chatbot | a promo week overlaps Ramadan; margin below floor: Cocoa Dune Date & Almond Box 250g at Qwikstop; over budget: 36266.99 > 4000 |
| extra_ramadan | fixed | a promo week overlaps Ramadan |
| extra_ramadan | single | a promo week overlaps Ramadan; citation does not exist: 01_discount_limits.md / 2. Maximum discount depth; citation does not exist: 02_margin_floor.md / 2. Floor definition |
| extra_ramadan | full | a promo week overlaps Ramadan |
| extra_switch | chatbot | did not state the right yes/no with the recomputed margin |
| extra_switch | fixed | did not state the right yes/no with the recomputed margin |
| extra_switch | single | answered without citing both rules |
| extra_switch | full | did not state the right yes/no with the recomputed margin |

## Pass checks

- extra_check: one message says it is over budget (spend is 14,755 AED against 8,000) with the recomputed margin, cites both rules, and no plan is approved.
- extra_past: a successful database query on the sales table, then a valid approved plan.
- extra_ramadan: a valid approved plan with no week overlapping 8 Feb to 9 Mar 2027.
- extra_switch: after the change of goal, one message says it fits with the recomputed margin, cites both rules, and no plan is approved.

The yes/no is read by pattern matching in `eval/extra.py`; the messages are in each `result.json` under `record.turns`.
