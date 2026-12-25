"""heldout_v2 (D-65): the two committed halves keep their shape, the AI half expects no
article an earlier set expects, and the KLAC half holds no KLAC text (D-54).

Whether every expected article is in the chunk store and in force is checked with the
data present: python scripts\\build_heldout_v2.py check
"""

import importlib.util
import json
import re
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EVAL = REPO / "data/eval"


def rows(name: str) -> list[dict]:
    return [json.loads(line) for line in (EVAL / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def script():
    spec = importlib.util.spec_from_file_location("build_heldout_v2", REPO / "scripts/build_heldout_v2.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def article_items(case: dict) -> list[dict]:
    return [item for item in case["expected"] if item.get("article_number")]


def test_ai_half_has_fifty_locked_questions_written_from_articles():
    cases = rows("heldout_v2_ai.jsonl")
    assert [case["id"] for case in cases] == [f"H2-AI-{n:03d}" for n in range(1, 51)]
    for case in cases:
        assert case["answerable"] is True and case["locked"] is True and case["reviewed"] is False
        assert case["ground_truth_source"] == "claude:article-text" and case["ground_truth"]
        assert article_items(case), case["id"]
        for item in case["expected"]:
            assert {"source_path", "article_number", "document_title"} <= item.keys(), case["id"]
        # Everyday wording: no article number in the question.
        assert not re.search(r"제\s*\d+\s*조", case["question"]), case["id"]


def test_ai_half_expects_no_article_an_earlier_set_expects():
    earlier = {
        (item.get("document_title", ""), item["article_number"])
        for name in script().EARLIER_SETS
        for case in rows(name)
        for item in case.get("expected", [])
        if item.get("article_number")
    }
    reused = [
        (case["id"], item["document_title"], item["article_number"])
        for case in rows("heldout_v2_ai.jsonl")
        for item in article_items(case)
        if (item["document_title"], item["article_number"]) in earlier
    ]
    assert reused == []


def test_klac_half_accepts_each_groups_quota_and_holds_no_klac_text():
    specs = rows("heldout_v2_klac.jsonl")
    accepted = [spec for spec in specs if spec["decision"] == "accepted"]
    assert [spec["id"] for spec in accepted] == [f"H2-KL-{n:03d}" for n in range(1, 51)]
    assert Counter(spec["group"] for spec in accepted) == {group: wanted for group, wanted, _ in script().GROUPS}
    for spec in specs:
        assert not {"question", "klac_answer", "ground_truth", "laws", "precedents"} & spec.keys()
        assert re.fullmatch(r"[0-9a-f]{64}", spec["question_sha256"])
        assert spec["decision"] in {"accepted", "rejected"}
        if spec["decision"] == "accepted":
            assert article_items(spec), spec["id"]
        else:
            assert re.match(r"(not_legal|no_statute|not_in_store|outdated|duplicate):", spec["reason"]), spec["candidate"]
    assert len({(spec["source_file"], spec["row"]) for spec in specs}) == len(specs)


def test_klac_candidates_were_screened_in_order_without_skipping():
    by_group: dict[str, list[int]] = {}
    for spec in rows("heldout_v2_klac.jsonl"):
        group, number = spec["candidate"].split("#")
        assert group == spec["group"]
        by_group.setdefault(group, []).append(int(number))
    for group, numbers in by_group.items():
        assert numbers == list(range(1, len(numbers) + 1)), group
