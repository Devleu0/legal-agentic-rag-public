"""scripts/significance_claims.py: pairs, Holm, exact McNemar and the permutation test
on small hand-made claims reports (no API call)."""

import importlib.util
import json
import random
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "significance_claims.py"
spec = importlib.util.spec_from_file_location("significance_claims", SCRIPT)
sig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sig)


def answer(correct=0, wrong=0, unverifiable=0, withheld=False):
    if withheld:
        return {"withheld": True, "claims": None}
    claims = [{"verdict": "correct"}] * correct + [{"verdict": "wrong"}] * wrong + [{"verdict": "unverifiable"}] * unverifiable
    return {"withheld": False, "claims": claims}


def case(qid, ours, alone):
    return {"id": qid, "systems": {"ours": ours, "alone": alone}}


def test_pairs_keep_only_questions_both_answered():
    report = {"cases": [
        case("H2-KL-1", answer(3), answer(2, 1)),
        case("H2-KL-2", answer(withheld=True), answer(1)),
        case("H2-AI-1", answer(2), answer(withheld=True)),
    ]}
    rows = sig.pairs(report)
    assert [r["id"] for r in rows] == ["H2-KL-1"]
    assert rows[0]["alone"] == {"correct": 2, "wrong": 1, "unverifiable": 0, "claims": 3}


def test_correct_rate_pools_claims_over_questions():
    rows = sig.pairs({"cases": [case("a", answer(9, 1), answer(1, 1)), case("b", answer(1), answer(1, 0, 3))]})
    assert sig.MEASURES["correct_rate"](rows, "ours") == pytest.approx(10 / 11)
    assert sig.MEASURES["correct_rate"](rows, "alone") == pytest.approx(2 / 6)
    assert sig.MEASURES["correct_rate_without_unverifiable"](rows, "alone") == pytest.approx(2 / 3)
    assert sig.MEASURES["wrong_per_answer"](rows, "ours") == pytest.approx(0.5)


def test_holm_steps_up_and_stays_monotone():
    adjusted = sig.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})


def test_mcnemar_exact_counts_discordant_questions():
    rows = sig.pairs({"cases": [case(str(i), answer(1), answer(0, 1)) for i in range(6)]})
    result = sig.mcnemar_exact(rows)
    assert (result["only_ours_wrong"], result["only_alone_wrong"]) == (0, 6)
    assert result["p"] == pytest.approx(2 / 64)


def test_permutation_finds_no_difference_between_identical_systems():
    rows = sig.pairs({"cases": [case(str(i), answer(2, i % 2), answer(2, i % 2)) for i in range(10)]})
    assert sig.permutation_p(sig.MEASURES["wrong_per_answer"], rows, 200, random.Random(0)) == 1.0


def test_permutation_flags_a_consistent_difference():
    rows = sig.pairs({"cases": [case(str(i), answer(5), answer(3, 2)) for i in range(20)]})
    # Every question favours ours, so only the all-unflipped and all-flipped draws are as extreme.
    assert sig.permutation_p(sig.MEASURES["correct_rate"], rows, 2000, random.Random(0)) < 0.01


def test_withheld_by_ours_lists_only_questions_alone_answered():
    report = {"cases": [
        case("a", answer(withheld=True), answer(1, 1)),
        case("b", answer(withheld=True), answer(withheld=True)),
        case("c", answer(2), answer(2)),
    ]}
    assert sig.withheld_by_ours(report) == [{"id": "a", "alone": {"correct": 1, "wrong": 1, "unverifiable": 0, "claims": 2}}]


def test_withheld_sensitivity_finds_the_tipping_point():
    cases = [case(str(i), answer(5), answer(4, 1)) for i in range(12)] + [case("w", answer(withheld=True), answer(4, 1))]
    report = {"cases": cases}
    result = sig.withheld_sensitivity(report, sig.pairs(report), 500, 0, max_k=30)
    assert result["withheld_questions"] == 1
    # Ours as alone on the withheld question: still one wrong claim fewer on 12 of 13.
    assert result["ours_as_alone"]["wrong_per_answer"]["difference"] == pytest.approx(-12 / 13, abs=1e-4)
    tip = result["tipping_point"]["wrong_per_answer"]
    # One question with k wrong claims widens the null spread fast: significance goes long
    # before the k = 13 that would cancel the 12 saved wrong claims.
    assert 1 <= tip["k"] < 13 and tip["p"] >= 0.05 and tip["difference"] < 0


def test_pooled_averages_model_effects_and_compares_them():
    strong = sig.pairs({"cases": [case(str(i), answer(5), answer(1, 0, 4)) for i in range(15)]})
    weak = sig.pairs({"cases": [case(str(i), answer(5), answer(4, 0, 1)) for i in range(15)]})
    result = sig.pooled([strong, weak], ["s", "w"], 500, 200, 0)
    assert result["correct_rate"]["difference"] == pytest.approx((0.8 + 0.2) / 2)
    assert result["correct_rate"]["p"] < 0.01
    assert result["correct_rate"]["heterogeneity"]["s - w"]["difference"] == pytest.approx(0.6)


def test_keep_from_drops_earlier_cases():
    report = {"answer_model": "m", "cases": [case(str(i), answer(1), answer(1)) for i in range(5)]}
    assert [c["id"] for c in sig.keep_from(report, 4)["cases"]] == ["3", "4"]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPT.parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_judge_agreement_kappa_and_ac1():
    agree = load_script("judge_agreement")
    rows = [("ours", "correct", "correct")] * 8 + [("ours", "wrong", "wrong"), ("ours", "correct", "wrong")]
    result = agree.agreement(rows)
    assert result["agreement"] == pytest.approx(0.9)
    # first judge: 9 correct, 1 wrong; second: 8 correct, 2 wrong -> chance 0.74
    assert result["kappa"] == pytest.approx((0.9 - 0.74) / 0.26)
    assert result["correct_vs_wrong"] == pytest.approx(0.1)
    assert -1 <= result["ac1"] <= 1


def test_judge_agreement_refuses_different_claims():
    agree = load_script("judge_agreement")
    first = {"cases": [{"id": "a", "systems": {"ours": {"claims": [{"claim": "x", "verdict": "correct"}]}}}]}
    second = {"cases": [{"id": "a", "systems": {"ours": {"claims": [{"claim": "y", "verdict": "correct"}]}}}]}
    with pytest.raises(ValueError):
        agree.aligned(first, second)


def test_redaction_hashes_klac_text_only():
    redact = load_script("redact_klac_reports")
    report = {
        "ours_report": "data/eval/klac/reports/trust_1.json",
        "cases": [
            {"id": "H2-KL-001", "question": "비밀 질문", "interpretation": {"query": "비밀 검색어", "laws": ["민법"]}, "answer": "답"},
            {"id": "H2-AI-001", "question": "공개 질문"},
        ],
    }
    out = redact.redact(report)
    assert out["ours_report"] == "data/eval/reports/trust_1.json"
    assert out["cases"][0]["question"].startswith("[공단 상담 질문 비공개 · sha256:")
    assert "비밀" not in json.dumps(out, ensure_ascii=False)
    assert out["cases"][0]["interpretation"]["laws"] == ["민법"] and out["cases"][0]["answer"] == "답"
    assert out["cases"][1]["question"] == "공개 질문"
