"""Hybrid BM25 + dense retrieval over the markdown knowledge base.

Each markdown file in docs_kb/ is split into numbered sections (lines
that look like "## 1. Title"). Each section becomes one retrievable
chunk: {doc, section, text}.

Ranking combines two methods by reciprocal rank fusion (RRF):
  - BM25 (rank_bm25), good at exact keyword overlap.
  - Dense embeddings (fastembed, BAAI/bge-small-en-v1.5, CPU), good at
    matching meaning when the words differ.
Each chunk scores 1 / (RRF_K + rank) in each ranking, and the two are
added.

RRF scores only reflect rank order, so they cannot tell whether anything
matches at all. "not found" is decided separately: both the lexical score
(squashed BM25 averaged with TF-IDF cosine) and the best dense cosine
must be below their thresholds.
"""

import os
import re
from functools import lru_cache

import numpy as np
from fastembed import TextEmbedding
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

NOT_FOUND = "not found"
NOT_FOUND_THRESHOLD = 0.40
BM25_SATURATION = 2.0  # bm25_score / (bm25_score + this) squashes to 0-1
DENSE_MODEL = "BAAI/bge-small-en-v1.5"
# Midway between the lowest best-cosine of the 10 answerable test questions
# (0.726) and the highest of the 5 unanswerable ones (0.663).
DENSE_THRESHOLD = 0.69
RRF_K = 60  # the usual constant for reciprocal rank fusion
MODEL_CACHE = os.path.expanduser("~/.cache/fastembed")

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


@lru_cache(maxsize=1)
def _dense_model():
    """Load the embedding model once (downloaded on first use)."""
    return TextEmbedding(DENSE_MODEL, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH", MODEL_CACHE))


def _rrf(scores, keep):
    """1 / (RRF_K + rank) for each kept chunk, 0 for the rest."""
    fused = np.zeros(len(scores))
    order = [i for i in np.argsort(-scores, kind="stable") if keep[i]]
    for rank, i in enumerate(order, start=1):
        fused[i] = 1.0 / (RRF_K + rank)
    return fused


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
        self.dense_matrix = np.array(list(_dense_model().passage_embed(corpus)))

    def lexical_scores(self, query_text):
        """Absolute 0-1 scores, so a poor best match stays low."""
        bm25_scores = np.array(self.bm25.get_scores(_tokenize(query_text)))
        bm25_norm = bm25_scores / (bm25_scores + BM25_SATURATION)

        q_vec = self.tfidf.transform([query_text])
        tfidf_norm = (self.tfidf_matrix @ q_vec.T).toarray().ravel()
        return 0.5 * bm25_norm + 0.5 * tfidf_norm

    def dense_scores(self, query_text):
        """Cosine similarity (the model returns unit-length vectors)."""
        query_vector = next(iter(_dense_model().query_embed([query_text])))
        return self.dense_matrix @ query_vector

    def rrf_scores(self, query_text, dense=None):
        bm25_scores = np.array(self.bm25.get_scores(_tokenize(query_text)))
        if dense is None:
            dense = self.dense_scores(query_text)
        # A chunk sharing no word with the query gets no BM25 rank.
        return _rrf(bm25_scores, bm25_scores > 0) + _rrf(dense, np.ones(len(dense), bool))

    def search(self, query_text, top_k=3, threshold=NOT_FOUND_THRESHOLD,
               dense_threshold=DENSE_THRESHOLD):
        dense = self.dense_scores(query_text)
        lexical_best = self.lexical_scores(query_text).max()
        if lexical_best < threshold and dense.max() < dense_threshold:
            return NOT_FOUND

        combined = self.rrf_scores(query_text, dense)
        order = np.argsort(-combined, kind="stable")[:top_k]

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
