"""Hybrid BM25 + TF-IDF retrieval over the markdown knowledge base.

Each markdown file in docs_kb/ is split into numbered sections (lines
that look like "## 1. Title"). Each section becomes one retrievable
chunk: {doc, section, text}.

Retrieval scores every chunk with two methods and combines them:
  - BM25 (rank_bm25), good at exact keyword overlap.
  - TF-IDF cosine similarity (scikit-learn), good at softer overlap.
Both scores are rescaled to 0-1 (divided by the best score in that
query's ranking) and averaged with equal weight. If the best combined
score is below NOT_FOUND_THRESHOLD, the query is reported as
"not found" instead of returning a weak match.
"""

import os
import re

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

NOT_FOUND = "not found"
NOT_FOUND_THRESHOLD = 0.40
BM25_SATURATION = 2.0  # bm25_score / (bm25_score + this) squashes to 0-1

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_KB_FOLDER = os.path.join(HERE, "..", "docs_kb")

_SECTION_RE = re.compile(r"^##\s+(\d+)\.\s+(.*)$")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text):
    tokens = _TOKEN_RE.findall(text.lower())
    return [t for t in tokens if t not in ENGLISH_STOP_WORDS]


def load_sections(folder):
    """Split every .md file in folder into numbered sections."""
    sections = []
    for fname in sorted(os.listdir(folder)):
        if not fname.endswith(".md"):
            continue
        path = os.path.join(folder, fname)
        with open(path) as f:
            lines = f.readlines()

        title_line = lines[0].lstrip("#").strip() if lines else fname
        current = None
        for line in lines:
            m = _SECTION_RE.match(line.strip())
            if m:
                if current is not None:
                    sections.append(current)
                current = {
                    "doc": title_line,
                    "file": fname,
                    "section": f"{m.group(1)}. {m.group(2)}",
                    "text": m.group(2) + "\n",
                }
            elif current is not None:
                current["text"] += line
        if current is not None:
            sections.append(current)
    for s in sections:
        s["text"] = s["text"].strip()
    return sections


class RagIndex:
    def __init__(self, folders):
        self.sections = []
        for folder in folders:
            self.sections.extend(load_sections(folder))
        if not self.sections:
            raise ValueError(f"no sections found in {folders}")

        corpus = [s["text"] for s in self.sections]
        tokenized = [_tokenize(t) for t in corpus]
        self.bm25 = BM25Okapi(tokenized)

        self.tfidf = TfidfVectorizer(tokenizer=_tokenize, token_pattern=None)
        self.tfidf_matrix = self.tfidf.fit_transform(corpus)

    def search(self, query_text, top_k=3, threshold=NOT_FOUND_THRESHOLD):
        # Both scores are squashed to an absolute 0-1 scale (not rescaled
        # by the best score *within this query*), so a query with no real
        # match cannot be dragged up to 1.0 just because it has a
        # least-bad candidate.
        q_tokens = _tokenize(query_text)
        bm25_scores = np.array(self.bm25.get_scores(q_tokens))
        bm25_norm = bm25_scores / (bm25_scores + BM25_SATURATION)

        q_vec = self.tfidf.transform([query_text])
        tfidf_norm = (self.tfidf_matrix @ q_vec.T).toarray().ravel()

        combined = 0.5 * bm25_norm + 0.5 * tfidf_norm
        order = np.argsort(-combined)[:top_k]

        if combined[order[0]] < threshold:
            return NOT_FOUND

        hits = []
        for i in order:
            s = self.sections[i]
            hits.append(
                {
                    "doc": s["doc"],
                    "file": s["file"],
                    "section": s["section"],
                    "text": s["text"],
                    "score": round(float(combined[i]), 4),
                }
            )
        return hits


def build_index(extra_folder=None):
    folders = [DEFAULT_KB_FOLDER]
    if extra_folder:
        folders.append(extra_folder)
    return RagIndex(folders)
