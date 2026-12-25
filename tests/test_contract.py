import json

import pytest
from fastapi.testclient import TestClient

from legal_agentic_rag import main
from legal_agentic_rag.contract import (
    RULES,
    RULES_BY_ID,
    SEVERITY_LABELS,
    check_contract,
    parse_findings,
    split_clauses,
)
from tests.claude_fake import FakeClaude, user_text

CONTRACT = """주택임대차 표준계약서

제1조 (보증금과 차임) 보증금 금 50,000,000원, 차임 매월 500,000원으로 한다.
제2조 (임대차기간) 임대차기간은 2026년 3월 1일부터 1년으로 한다.

[특약사항]
1. 임차인은 계약갱신요구권을 행사하지 않기로 한다.
2. 차임을 1회라도 연체하면 임대인은 즉시 계약을 해지할 수 있다.
3. 임차인의 연락처 010-1234-5678
4. 임차인은 2년 이상 거주할 수 있다.

임대인 (인)
"""


def test_clauses_start_at_articles_items_and_blank_lines():
    clauses = split_clauses(CONTRACT)
    texts = [clause.text for clause in clauses]
    assert texts[0] == "주택임대차 표준계약서"
    assert texts[1].startswith("제1조 (보증금과 차임)")
    assert texts[3] == "[특약사항]"
    assert texts[4] == "1. 임차인은 계약갱신요구권을 행사하지 않기로 한다."
    # A signature line holds a name, not a term.
    assert all("(인)" not in text for text in texts)
    assert split_clauses("제1조 임대인은 보증금을 돌려준다.\n\n임대인 성명 김집주 주소 서울시 (인)")[-1].text.startswith("제1조")
    assert [clause.number for clause in clauses] == list(range(1, len(clauses) + 1))


def test_lines_without_a_clause_start_join_the_clause_above():
    clauses = split_clauses("제1조 임대인은\n보증금을 계약 종료일에 돌려준다.\n제2조 임차인은 월세를 낸다.")
    assert [clause.text for clause in clauses] == [
        "제1조 임대인은 보증금을 계약 종료일에 돌려준다.",
        "제2조 임차인은 월세를 낸다.",
    ]


def _number(text: str) -> int:
    return next(clause.number for clause in split_clauses(CONTRACT) if clause.text.startswith(text))


def test_a_finding_needs_the_clauses_own_words():
    clauses = split_clauses(CONTRACT)
    waiver = _number("1. 임차인은")
    content = json.dumps(
        {
            "findings": [
                {"clause": waiver, "rule": "renewal_waiver", "quote": "임차인은 계약갱신요구권을 행사하지 않기로 한다"},
                # Paraphrased: not the clause's words.
                {"clause": waiver, "rule": "short_term", "quote": "임차인은 갱신을 요구할 수 없다는 내용"},
                {"clause": waiver, "rule": "renewal_waiver", "quote": "임차인은 계약갱신요구권을 행사하지 않기로 한다"},
                {"clause": 999, "rule": "renewal_waiver", "quote": "임차인은 계약갱신요구권을 행사하지 않기로 한다"},
                {"clause": waiver, "rule": "made_up", "quote": "임차인은 계약갱신요구권을 행사하지 않기로 한다"},
            ]
        }
    )
    assert parse_findings(content, clauses) == [
        {"clause": waiver, "rule": "renewal_waiver", "quote": "임차인은 계약갱신요구권을 행사하지 않기로 한다"}
    ]
    assert parse_findings("not json", clauses) == []
    assert parse_findings('{"findings": "none"}', clauses) == []


class Store:
    """The two articles of one rule, as stored."""

    TEXTS = {
        ("민법", "제640조"): "##### 제640조 (차임연체와 해지)\n\n건물 기타 공작물의 임대차에는 임차인의 차임연체액이 2기의 차임액에 달하는 때에는 임대인은 계약을 해지할 수 있다.",
        ("민법", "제652조"): "##### 제652조 (강행규정)\n\n제640조 … 규정에 위반하는 약정으로 임차인이나 전차인에게 불리한 것은 그 효력이 없다.",
        ("주택임대차보호법", "제6조의3"): "##### 제6조의3 (계약갱신 요구 등)\n\n**①** 다른 내용만 있는 조문",
    }

    def find_article(self, law, article):
        text = self.TEXTS.get((law, article))
        return [{"text": text, "metadata": {"source_url": "https://law.go.kr/x", "effective_date": "2026-03-17"}}] if text else []


def test_check_contract_states_the_rules_words_with_the_articles_and_hides_numbers():
    clauses = split_clauses(CONTRACT)
    reply = json.dumps(
        {
            "findings": [
                {"clause": _number("2. 차임을"), "rule": "one_missed_rent", "quote": "차임을 1회라도 연체하면 임대인은 즉시 계약을 해지할 수 있다"},
                {"clause": _number("제2조"), "rule": "short_term", "quote": "2026년 3월 1일부터 1년으로 한다"},
                {"clause": _number("1. 임차인은"), "rule": "renewal_waiver", "quote": "계약갱신요구권을 행사하지 않기로 한다"},
            ]
        },
        ensure_ascii=False,
    )
    client = FakeClaude(other=f"```json\n{reply}\n```")
    result = check_contract(CONTRACT, client, "claude-sonnet-5-5", Store())

    sent = user_text(client.calls[0])
    assert "010-1234-5678" not in sent and "[전화번호]" in sent
    assert "renewal_waiver" in sent  # the rules are listed for the model

    assert [finding["rule"] for finding in result["findings"]] == ["renewal_waiver", "one_missed_rent", "short_term"]
    rent = result["findings"][1]
    assert rent["explanation"] == RULES_BY_ID["one_missed_rent"].explanation
    assert rent["severity_label"] == SEVERITY_LABELS["invalid"]
    assert [(b["law"], b["article"], len(b["quotes"])) for b in rent["basis"]] == [("민법", "제640조", 1), ("민법", "제652조", 1)]
    # A sentence not in the stored article is not marked; a missing article is named only.
    waiver = result["findings"][0]["basis"]
    assert waiver[0]["text"] and waiver[0]["quotes"] == []
    assert waiver[1] == {"law": "주택임대차보호법", "article": "제10조", "text": "", "source_url": "", "effective_date": "", "quotes": []}
    assert len(result["clauses"]) == len(clauses)
    assert [rule["id"] for rule in result["rules"]] == [rule.id for rule in RULES]


def test_a_text_without_clauses_is_refused():
    with pytest.raises(ValueError):
        check_contract("\n\n  \n", FakeClaude(other='{"findings": []}'), "claude-sonnet-5-5")


def test_every_rule_has_a_known_severity_and_articles():
    assert len({rule.id for rule in RULES}) == len(RULES)
    for rule in RULES:
        assert rule.severity in SEVERITY_LABELS
        assert rule.basis and rule.explanation and rule.action and rule.look_for


@pytest.fixture
def contract_api(monkeypatch, tmp_path):
    client = FakeClaude(other='{"findings": []}')
    monkeypatch.setattr(main, "_claude", lambda: client)
    monkeypatch.setattr(main, "_chunk_store_or_none", lambda: None)
    monkeypatch.delenv("QUERY_RATE_LIMIT_PER_MINUTE", raising=False)
    return TestClient(main.app), client


def test_contract_endpoint_checks_without_search_or_audit(contract_api, monkeypatch):
    api, client = contract_api
    monkeypatch.setattr(main, "_services", lambda: pytest.fail("the contract check needs no search"))
    monkeypatch.setattr(main, "_audit", lambda: pytest.fail("the contract is not kept"))
    response = api.post("/contract/check", json={"text": CONTRACT})
    assert response.status_code == 200
    assert response.json()["findings"] == []
    assert len(client.calls) == 1


def test_contract_endpoint_rejects_text_with_no_clause(contract_api):
    api, _ = contract_api
    assert api.post("/contract/check", json={"text": "(인)\n\n(인)\n\n(인)\n\n(인)\n\n(인)\n\n"}).status_code == 422
    assert api.post("/contract/check", json={"text": "짧음"}).status_code == 422
