from evaluate import load_questions, percentile, summarise
from rag.config import ROOT


def test_question_set_shape():
    qs = load_questions(ROOT / "questions.jsonl")
    counts = {}
    for q in qs:
        counts[q["category"]] = counts.get(q["category"], 0) + 1
        assert {"id", "question", "category", "gold_answer", "gold_passages"} <= set(q)
    assert counts == {"single_passage": 9, "table_lookup": 4, "multi_document": 2,
                      "version_dependent": 1, "unanswerable": 4}


def test_percentile():
    assert percentile([1, 2, 3, 4, 5], 50) == 3
    assert percentile([1, 2], 95) == 1.95


def test_summary_counts_hits_and_refusals(index):
    qs = load_questions(ROOT / "questions.jsonl")
    results = []
    for q in qs:
        results.append({"id": q["id"], "refused": q["category"] == "unanswerable",
                        "retrieved": [], "retained": [], "termination": "x", "latency_s": 1.0})
    s = summarise(qs, results, index, 8)
    assert s["per_category"]["unanswerable"]["refused"] == 4
    assert s["per_category"]["single_passage"]["hit_at_k"] == 0
    assert s["latency_median_s"] == 1.0
