import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from legal_agentic_rag.eval.runs import JsonCache, cache_key, iter_jsonl, read_jsonl, report_path, write_report


def test_read_jsonl_skips_blank_lines_and_keeps_korean(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows = [{"id": "KLAC-001", "question": "보증금을 못 받았어요"}, {"id": "KLAC-002", "score": None}]
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n\n  \n", encoding="utf-8")
    assert read_jsonl(path) == rows
    assert read_jsonl(str(path)) == rows


def test_read_jsonl_keeps_a_line_separator_inside_a_string(tmp_path):
    """json.dumps(ensure_ascii=False) leaves U+2028 as is; str.splitlines(), which the old
    copies used, split such a row in two and failed on it."""
    path = tmp_path / "rows.jsonl"
    row = {"answer": "첫 줄 둘째 줄"}
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    assert read_jsonl(path) == [row]


def test_a_bad_line_names_the_file_and_line(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text('{"a": 1}\n{"a": \n', encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(f"Invalid JSONL at {path}:2")):
        read_jsonl(path)


def test_iter_jsonl_reads_lazily(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text('{"a": 1}\nnot json\n', encoding="utf-8")
    rows = iter_jsonl(path)
    assert next(rows) == {"a": 1}  # the bad second line is not read yet
    with pytest.raises(ValueError):
        next(rows)


@pytest.mark.parametrize(
    "parts",
    [
        ("claude-sonnet-5-5", "medium", "프롬프트", "질문"),
        ("a|b", "", "줄\n바꿈", " "),
        ("only one",),
        (),
    ],
)
def test_cache_key_is_the_formula_every_cache_used(parts):
    # The formula each script wrote out before it moved to runs.cache_key.
    assert cache_key(*parts) == hashlib.sha256("|".join([*parts]).encode()).hexdigest()


def test_cache_key_known_value():
    # A fixed value, so a change to the formula shows up even if the test above changes with it.
    assert cache_key("claude-sonnet-5-5", "medium", "질문") == "2bc34a8f4f634a5001b0ca7a801adeddd044c54aae9e42c99659133161d52422"


def test_json_cache_reads_and_writes_the_same_text_as_before(tmp_path):
    path = tmp_path / "eval_cache" / "answers.json"
    path.parent.mkdir()
    old = {"k1": "답변", "k2": {"verdict": "correct", "n": 1}}
    path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")

    cache = JsonCache(path)
    assert "k1" in cache and cache["k2"] == {"verdict": "correct", "n": 1} and cache.get("nope") is None
    assert cache.get("nope", {}) == {} and len(cache) == 2
    cache.put("k3", "새 답")
    assert json.loads(path.read_text(encoding="utf-8")) == old  # save_every=None: not written yet
    cache.save()
    assert path.read_text(encoding="utf-8") == json.dumps({**old, "k3": "새 답"}, ensure_ascii=False)


def test_json_cache_indent_matches_the_rewrites_file(tmp_path):
    path = tmp_path / "rewrites.json"
    cache = JsonCache(path, indent=1)
    cache.put("질문", {"query": "q", "version": "abc"})
    cache.save()
    assert path.read_text(encoding="utf-8") == json.dumps({"질문": {"query": "q", "version": "abc"}}, ensure_ascii=False, indent=1)


def test_json_cache_save_every(tmp_path):
    every_one = JsonCache(tmp_path / "a" / "claims.json", save_every=1)
    every_one.put("k", [1])
    assert json.loads((tmp_path / "a" / "claims.json").read_text(encoding="utf-8")) == {"k": [1]}

    path = tmp_path / "verifications.json"
    every_25 = JsonCache(path, save_every=25)
    for n in range(24):
        every_25.put(f"k{n}", n)
    assert not path.exists()
    every_25.put("k24", 24)
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 25
    every_25.put("k25", 25)
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 25  # the 26th waits for the 50th or save()


def test_json_cache_is_safe_to_share_between_threads(tmp_path):
    cache = JsonCache(tmp_path / "c.json", save_every=7)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda n: cache.put(f"k{n}", n), range(400)))
    cache.save()
    assert json.loads((tmp_path / "c.json").read_text(encoding="utf-8")) == {f"k{n}": n for n in range(400)}


def test_report_path_is_prefix_and_time(tmp_path):
    path = report_path(tmp_path / "reports", "trust_rewrite")
    assert path.parent.is_dir()
    assert re.fullmatch(r"trust_rewrite_\d{8}_\d{6}\.json", path.name)


def test_write_report_writes_and_prints(tmp_path, capsys):
    report = {"summary": {"정답": 3}, "cases": [1, 2]}
    path = write_report(report, tmp_path / "r.json", show=report["summary"])
    assert path.read_text(encoding="utf-8") == json.dumps(report, ensure_ascii=False, indent=1)
    assert capsys.readouterr().out == json.dumps({"정답": 3}, ensure_ascii=False, indent=1) + "\n"

    write_report(report, tmp_path / "r2.json", indent=2)
    assert (tmp_path / "r2.json").read_text(encoding="utf-8") == json.dumps(report, ensure_ascii=False, indent=2)
    assert capsys.readouterr().out == ""
