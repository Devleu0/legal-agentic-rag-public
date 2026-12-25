import json
from pathlib import Path

from legal_agentic_rag.eval import judging
from legal_agentic_rag.eval.scenarios import (
    BLIND_JUDGE_PROMPT,
    judge,
    judge_prompt_input,
    load_scenarios,
    without_sources,
)

SCENARIO = {
    "id": "L01",
    "message": "사장님이 어제 문자로 내일부터 나오지 말래요.",
    "user_facts": {"workplace_size": "5명 이상"},
    "actions": [
        {"id": "remedy", "text": "구제신청", "sources": [{"type": "law", "quote": "q"}]},
        {"id": "notice_pay", "text": "해고예고수당"},
    ],
    "wrong": [{"id": "small_workplace", "text": "5명 미만", "unsourced": True}],
    "deadline_sources": {"2027-01-16": {"rule": "r", "sources": []}},
}


def test_plain_gives_every_answer_the_same_shape_without_names():
    ours = "- 진단 한 줄\n할 일\n1. 노동위원회에 구제신청하세요. (2027-01-16까지)"
    theirs = "## 조치 방법\n**1)** [노동위원회](http://x)에 구제신청\n* ChatGPT 기준 안내\n---"
    assert judging.plain(ours) == "- 진단 한 줄\n할 일\n- 노동위원회에 구제신청하세요. (2027-01-16까지)"
    assert judging.plain(theirs) == "조치 방법\n- 노동위원회에 구제신청\n- 기준 안내"


def test_blind_judging_hides_item_ids_and_maps_the_verdict_back():
    prompt = judge_prompt_input(SCENARIO, "**진흥 법률 에이전트** 답: 구제신청하세요", blind=True)
    assert "remedy" not in prompt and "small_workplace" not in prompt and "진흥" not in prompt
    seen = {}

    def call(system, user):
        seen["system"] = system
        shown = {line.split(":")[0][2:]: line for line in user.splitlines() if line.startswith("- a") or line.startswith("- w")}
        remedy = next(k for k, line in shown.items() if "구제신청" in line and k.startswith("a"))
        return json.dumps({"actions": {remedy: True}, "wrong": {"w1": False}, "reason": "r"})

    judgment = judge(call, SCENARIO, "구제신청하세요", blind=True)
    assert seen["system"] == BLIND_JUDGE_PROMPT
    assert judgment["actions"] == {"remedy": True, "notice_pay": False}
    assert judgment["wrong"] == {"small_workplace": False}


def test_sources_do_not_change_what_caches_are_keyed_on():
    stripped = without_sources(SCENARIO)
    assert "deadline_sources" not in stripped
    assert all("sources" not in a and "unsourced" not in a for a in [*stripped["actions"], *stripped["wrong"]])
    assert judge_prompt_input(SCENARIO, "답") == judge_prompt_input(stripped, "답")


def test_majority_breaks_ties_as_told():
    assert judging.majority([True, True, False], tie=False) is True
    assert judging.majority([True, False], tie=False) is False
    assert judging.majority([True, False], tie=True) is True


def test_agreement_and_correlation():
    result = judging.agreement({"a": [True, True, False, False], "b": [True, False, False, False]})
    assert result["all_agree"] == 3 and result["pairs"][0]["agree_rate"] == 0.75
    assert result["pairs"][0]["kappa"] == 0.5
    assert judging.pearson([1, 2, 3], [2, 4, 6]) == 1.0
    assert judging.spearman([1, 2, 3, 4], [1, 3, 2, 4]) == 0.8
    assert judging.pearson([1, 1, 1], [1, 2, 3]) is None


def test_models_are_used_only_when_their_company_key_is_set(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert judging.usable(["claude-sonnet-5-5", "gemini-2.5-pro"]) == (["claude-sonnet-5-5"], ["GEMINI_API_KEY"])
    assert judging.default_judges(["claude-sonnet-5-5"]) == (["claude-sonnet-5-5"], ["GEMINI_API_KEY"])
    monkeypatch.setenv("GEMINI_API_KEY", "y")
    assert judging.default_judges(["claude-sonnet-5-5"])[0] == ["claude-sonnet-5-5", "gemini-3.5-flash-lite"]


def test_gpt_is_not_a_judge():
    import pytest

    with pytest.raises(ValueError):
        judging.provider("gpt-4.1")


def test_json_object_reads_wrapped_replies():
    assert judging.json_object('결과입니다:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert judging.json_object("없음") is None


def test_json_object_is_not_json_text_parsed():
    """Why json_object does not call llm.json_text (RF-2): they agree on an object, but
    json_text returns the first candidate that is any JSON, while json_object wants a
    dict and keeps looking."""
    from legal_agentic_rag import llm

    for reply in ('{"a": 1}', '앞말 {"a": 1} 뒷말', '```json\n{"a": 1}\n```'):
        assert judging.json_object(reply) == json.loads(llm.json_text(reply)) == {"a": 1}
    # A list holding an object: json_text keeps the list, json_object finds the object.
    assert json.loads(llm.json_text('[{"a": 1}]')) == [{"a": 1}]
    assert judging.json_object('[{"a": 1}]') == {"a": 1}
    # A bare number or string is JSON to json_text and nothing to json_object.
    assert llm.json_text("3") == "3" and judging.json_object("3") is None
    # No reply: json_object gives None, json_text expects text.
    assert judging.json_object(None) is None


def test_every_answer_key_item_has_sources_or_says_it_has_none():
    for scenario in load_scenarios(Path("data/eval/case_scenarios.jsonl")):
        items = [*scenario["actions"], *scenario.get("wrong", [])]
        items += [scenario["deadline_sources"][d] for d in scenario.get("deadlines", [])]
        for item in items:
            sources = item.get("sources", [])
            assert sources or item.get("unsourced"), (scenario["id"], item)
            for source in sources:
                assert source["type"] in ("law", "guide") and source["url"].startswith("https://")
                assert source["supports"] in ("direct", "partial")
                assert 0 < len(source["quote"].split()) <= 15, source["quote"]
            if "id" in item:
                assert item.get("unsourced", False) == (not any(s["supports"] == "direct" for s in sources))


def test_a_gemini_judge_answers_through_the_messages_shape(monkeypatch):
    from legal_agentic_rag import llm
    from legal_agentic_rag.eval import judging

    seen = {}

    def fake_caller(model):
        def call(system, user):
            seen.update(model=model, system=system, user=user)
            return '```json\n{"verdict": "correct"}\n```'

        return call

    monkeypatch.setattr(judging, "caller", fake_caller)
    claude = object()
    assert judging.judge_client("claude-sonnet-5-5", claude) is claude
    gemini = judging.judge_client("gemini-2.5-pro", claude)
    assert llm.ask_json(gemini, "gemini-2.5-pro", "채점할 답변", "채점 규칙", effort=None) == '{"verdict": "correct"}'
    assert seen == {"model": "gemini-2.5-pro", "system": "채점 규칙", "user": "채점할 답변"}
