import json

import pytest

from legal_agentic_rag.eval.retrieval_eval import (
    evaluate_retrieval,
    first_hit_rank,
    load_eval_set,
    matches_expected,
)


def _result(source_path, article_number=""):
    return {"metadata": {"source_path": source_path, "article_number": article_number}}


def test_matches_expected_requires_article_only_when_named():
    assert matches_expected(
        {"source_path": "law.md", "article_number": "제26조"},
        {"source_path": "law.md", "article_number": "제26조"},
    )
    assert not matches_expected(
        {"source_path": "law.md", "article_number": "제27조"},
        {"source_path": "law.md", "article_number": "제26조"},
    )
    assert matches_expected(
        {"source_path": "case.md", "article_number": ""}, {"source_path": "case.md"}
    )
    assert not matches_expected({"source_path": "other.md"}, {"source_path": "case.md"})


def test_first_hit_rank_accepts_any_expected_source():
    results = [_result("a.md"), _result("law.md", "제2조"), _result("case.md")]
    expected = [{"source_path": "case.md"}, {"source_path": "law.md", "article_number": "제2조"}]

    assert first_hit_rank(results, expected) == 2
    assert first_hit_rank(results, [{"source_path": "none.md"}]) is None


def test_evaluate_retrieval_reports_hits_and_mrr_by_category():
    cases = [
        {"id": "1", "category": "statute", "question": "q1", "answerable": True,
         "expected": [{"source_path": "law.md", "article_number": "제1조"}]},
        {"id": "2", "category": "precedent", "question": "q2", "answerable": True,
         "expected": [{"source_path": "case.md"}]},
        {"id": "3", "category": "unanswerable", "question": "q3", "answerable": False,
         "expected": []},
    ]
    results = {
        "q1": [_result("x.md"), _result("law.md", "제1조")],
        "q2": [_result("x.md")],
    }

    report = evaluate_retrieval(cases, lambda case, k: results[case["question"]][:k], k=10)

    assert report["summary"]["all"] == {
        "cases": 2, "hit@1": 0.0, "hit@5": 0.5, "hit@10": 0.5, "mrr": 0.25
    }
    assert report["summary"]["statute"]["mrr"] == 0.5
    assert [row["id"] for row in report["cases"]] == ["1", "2"]


def test_load_eval_set_rejects_answerable_case_without_expected(tmp_path):
    path = tmp_path / "eval.jsonl"
    path.write_text(
        json.dumps({"id": "1", "category": "statute", "question": "q",
                    "answerable": True, "expected": []}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="no expected source"):
        load_eval_set(path)
