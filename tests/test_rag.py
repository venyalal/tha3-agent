import pytest

from src.rag import NOT_FOUND, build_index

ANSWERABLE = [
    ("What is the maximum discount depth allowed?", "01_discount_limits.md"),
    ("What is the gross margin floor?", "02_margin_floor.md"),
    ("When is Ramadan in 2024?", "03_ramadan_calendar.md"),
    ("How much does a display cost at Sahara Mart?", "04_retailer_a_sahara_mart_terms.md"),
    ("What are Oasis Grocer payment terms?", "05_retailer_b_oasis_grocer_terms.md"),
    ("How much lead time does Qwikstop need?", "06_retailer_c_qwikstop_terms.md"),
    ("What was the Ramadan uplift for the Date and Almond Box?", "07_past_promo_results.md"),
    ("Which retailer has the highest average weekly volume?", "07_past_promo_results.md"),
    ("Who must approve a plan before an ics file is generated?", "08_approval_policy.md"),
    ("What happens if a human rejects a plan?", "08_approval_policy.md"),
]

UNANSWERABLE = [
    "What is the capital of France?",
    "How do I bake a sourdough bread?",
    "What is Mondelez's real market share in UAE?",
    "What is the airspeed velocity of an unladen swallow?",
    "What is the weather forecast for Dubai tomorrow?",
]


@pytest.fixture(scope="module")
def index():
    return build_index()


@pytest.mark.parametrize("question,expected_file", ANSWERABLE)
def test_answerable_hits_at_3(index, question, expected_file):
    result = index.search(question, top_k=3)
    assert result != NOT_FOUND, f"expected a hit for: {question}"
    files = [hit["file"] for hit in result]
    assert expected_file in files


@pytest.mark.parametrize("question", UNANSWERABLE)
def test_unanswerable_reports_not_found(index, question):
    assert index.search(question) == NOT_FOUND


def test_conflict_doc_excluded_by_default(index):
    files = {s["file"] for s in index.sections}
    assert "01_discount_limits_conflict.md" not in files


def test_extra_folder_can_be_indexed():
    idx = build_index(extra_folder="docs_kb_conflict")
    files = {s["file"] for s in idx.sections}
    assert "01_discount_limits_conflict.md" in files


def test_hit_returns_text_document_section_score(index):
    result = index.search("What is the gross margin floor?")
    assert result != NOT_FOUND
    hit = result[0]
    assert set(hit.keys()) >= {"doc", "file", "section", "text", "score"}
    assert hit["text"]


def test_not_found_needs_both_scores_low(index):
    question = "What is the gross margin floor?"
    assert index.search(question, threshold=2.0) != NOT_FOUND
    assert index.search(question, dense_threshold=2.0) != NOT_FOUND
    assert index.search(question, threshold=2.0, dense_threshold=2.0) == NOT_FOUND
