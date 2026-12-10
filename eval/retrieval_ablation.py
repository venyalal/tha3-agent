"""Compare retrievers and write eval/results/retrieval_ablation.md.

Run from the repo root: python -m eval.retrieval_ablation
"""

import os

import numpy as np

from src.rag import DENSE_THRESHOLD, NOT_FOUND, _tokenize, build_index
from tests.test_rag import ANSWERABLE, UNANSWERABLE

OUT = os.path.join(os.path.dirname(__file__), "results", "retrieval_ablation.md")

# NEW questions, written for this comparison before any retriever was run on
# them. Same order and expected files as the original ten in tests/test_rag.py.
PARAPHRASED = [
    "How far can we cut the price of an item at most?",
    "What is the lowest profitability a deal may have and still go forward?",
    "On which dates did the holy month of fasting fall two years before 2026?",
    "What is the price of an end-cap stand at the hypermarket?",
    "How long does the mid-size supermarket chain take to settle invoices?",
    "How early must we send a proposal to the convenience store chain?",
    "How much extra did the gift box sell during the fasting month?",
    "Which store chain shifts the most units each week?",
    "Whose sign-off is needed before a calendar invite is created?",
    "If the reviewer turns down a proposal, what comes next?",
]

# NEW questions with no answer in the documents, also written before any run.
# They are not used to choose the threshold.
HELD_OUT_UNANSWERABLE = [
    "What is the maximum discount allowed at Carrefour?",
    "How much does a TV advert cost in the UAE?",
    "What is the return policy for damaged chocolate stock?",
    "When is Diwali in 2027?",
    "Who is the chief executive of Sahara Mart?",
    "What is the shelf life of the Date and Almond Box?",
    "How do I reset my email password?",
    "Which airline flies from Dubai to Tokyo?",
    "What is the corporate tax rate in Saudi Arabia?",
    "Who won the football World Cup in 2022?",
]

# The OLD hybrid's constants, copied from src/rag.py before this change.
OLD_THRESHOLD = 0.40
OLD_BM25_SATURATION = 2.0


def tfidf_scores(index, question):
    q_vec = index.tfidf.transform([question])
    return (index.tfidf_matrix @ q_vec.T).toarray().ravel()


def old_scores(index, question):
    """The OLD hybrid score: squashed BM25 and TF-IDF, equal weight."""
    bm25 = np.array(index.bm25.get_scores(_tokenize(question)))
    bm25_norm = bm25 / (bm25 + OLD_BM25_SATURATION)
    return 0.5 * bm25_norm + 0.5 * tfidf_scores(index, question)


def ranked_files(index, scores):
    order = np.argsort(-np.asarray(scores), kind="stable")[:3]
    return [index.sections[i]["file"] for i in order]


def retrievers(index):
    """name -> function(question) giving the top 3 files, with no threshold."""
    return {
        "BM25": lambda q: ranked_files(index, index.bm25.get_scores(_tokenize(q))),
        "Dense": lambda q: ranked_files(index, index.dense_scores(q)),
        "TF-IDF": lambda q: ranked_files(index, tfidf_scores(index, q)),
        "OLD hybrid (BM25 + TF-IDF)": lambda q: ranked_files(index, old_scores(index, q)),
        "NEW hybrid (BM25 + dense, RRF)": lambda q: ranked_files(index, index.rrf_scores(q)),
    }


def new_files(index, question):
    result = index.search(question)
    return [] if result == NOT_FOUND else [h["file"] for h in result]


def old_files(index, question):
    scores = old_scores(index, question)
    return ranked_files(index, scores) if scores.max() >= OLD_THRESHOLD else []


def hit_cells(search, question_sets, expected):
    """hit@1 and hit@3 for each question set, as table cells."""
    cells = []
    for questions in question_sets:
        results = [search(q) for q in questions]
        for k in (1, 3):
            found = sum(want in got[:k] for got, want in zip(results, expected))
            cells.append(f"{found}/{len(questions)}")
    return cells


def row(name, cells):
    return f"| {name} | " + " | ".join(cells) + " |"


def report(index):
    original = [q for q, _ in ANSWERABLE]
    expected = [f for _, f in ANSWERABLE]
    sets = [original, PARAPHRASED]
    lines = [
        "# Retrieval comparison",
        "",
        "Written by `python -m eval.retrieval_ablation`.",
        "",
        f"Metric: hit@k = number of questions (out of {len(original)}) where the expected "
        "document is among the top k sections.",
        "The original questions are those in `tests/test_rag.py`. No paraphrased set "
        "existed in the repo, so the paraphrased questions are new, written for this "
        "comparison before any retriever was run on them. Nothing was tuned on them.",
        "",
        "## Ranking only (no not-found threshold)",
        "",
        "| Retriever | Original hit@1 | Original hit@3 | Paraphrased hit@1 | Paraphrased hit@3 |",
        "|---|---|---|---|---|",
    ]
    for name, search in retrievers(index).items():
        lines.append(row(name, hit_cells(search, sets, expected)))

    lines += [
        "",
        "## With the not-found threshold (as the app runs)",
        "",
        "A question reported as not found counts as a miss. The last two columns count "
        "unanswerable questions correctly reported as not found (higher is better).",
        "",
        "| Retriever | Original hit@1 | Original hit@3 | Paraphrased hit@1 | Paraphrased hit@3 "
        "| Not found, existing | Not found, held out |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, files in (("OLD hybrid", old_files), ("NEW hybrid", new_files)):
        search = lambda q: files(index, q)
        cells = hit_cells(search, sets, expected)
        cells += [f"{sum(not search(q) for q in s)}/{len(s)}"
                  for s in (UNANSWERABLE, HELD_OUT_UNANSWERABLE)]
        lines.append(row(name, cells))

    answerable_cos = [index.dense_scores(q).max() for q in original]
    unanswerable_cos = [index.dense_scores(q).max() for q in UNANSWERABLE]
    lines += [
        "",
        "## How the threshold was chosen",
        "",
        "The NEW hybrid says not found only if both tests fail: the old lexical score is "
        f"below {OLD_THRESHOLD} and the best dense cosine is below {DENSE_THRESHOLD}. So it "
        "attempts every question the OLD hybrid attempts, and possibly more.",
        "The dense threshold uses only the original ten and the five existing unanswerable "
        f"questions: best cosine {min(answerable_cos):.3f} to {max(answerable_cos):.3f} for "
        f"answerable, {min(unanswerable_cos):.3f} to {max(unanswerable_cos):.3f} for "
        "unanswerable. With so few questions this is a rough setting. The held-out "
        "unanswerable questions are new and were not used to choose it.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    text = report(build_index())
    with open(OUT, "w") as f:
        f.write(text)
    print(text)
