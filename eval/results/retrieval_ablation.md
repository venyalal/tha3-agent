# Retrieval comparison

Written by `python -m eval.retrieval_ablation`.

Metric: hit@k = number of questions (out of 10) where the expected document is among the top k sections.
The original questions are those in `tests/test_rag.py`. No paraphrased set existed in the repo, so the paraphrased questions are new, written for this comparison before any retriever was run on them. Nothing was tuned on them.

## Ranking only (no not-found threshold)

| Retriever | Original hit@1 | Original hit@3 | Paraphrased hit@1 | Paraphrased hit@3 |
|---|---|---|---|---|
| BM25 | 7/10 | 9/10 | 4/10 | 8/10 |
| Dense | 9/10 | 9/10 | 7/10 | 10/10 |
| TF-IDF | 6/10 | 9/10 | 4/10 | 7/10 |
| OLD hybrid (BM25 + TF-IDF) | 7/10 | 10/10 | 4/10 | 7/10 |
| NEW hybrid (BM25 + dense, RRF) | 8/10 | 10/10 | 8/10 | 10/10 |

## With the not-found threshold (as the app runs)

A question reported as not found counts as a miss. The last two columns count unanswerable questions correctly reported as not found (higher is better).

| Retriever | Original hit@1 | Original hit@3 | Paraphrased hit@1 | Paraphrased hit@3 | Not found, existing | Not found, held out |
|---|---|---|---|---|---|---|
| OLD hybrid | 7/10 | 10/10 | 3/10 | 6/10 | 5/5 | 4/10 |
| NEW hybrid | 8/10 | 10/10 | 6/10 | 8/10 | 5/5 | 4/10 |

## How the threshold was chosen

The NEW hybrid says not found only if both tests fail: the old lexical score is below 0.4 and the best dense cosine is below 0.69. So it attempts every question the OLD hybrid attempts, and possibly more.
The dense threshold uses only the original ten and the five existing unanswerable questions: best cosine 0.726 to 0.919 for answerable, 0.438 to 0.663 for unanswerable. With so few questions this is a rough setting. The held-out unanswerable questions are new and were not used to choose it.
