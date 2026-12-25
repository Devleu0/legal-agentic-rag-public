from pathlib import Path
from types import SimpleNamespace

from claude_fake import FakeClaude

from legal_agentic_rag.eval.scenarios import (
    amounts_in,
    ask_score,
    dates_in,
    load_scenarios,
    number_check,
    parse_judgment,
    score,
    simulate,
    summarize,
)

SCENARIO = {
    "id": "L01",
    "domain": "labor",
    "issue": "dismissal",
    "message": "사장님이 어제 문자로 내일부터 나오지 말래요.",
    "user_facts": {"workplace_size": "5명 이상", "start_date": "2026-06-01", "dismissal_date": "2026-10-16"},
    "ask": ["workplace_size", "start_date"],
    "actions": [{"id": "remedy", "text": "구제신청"}, {"id": "notice_pay", "text": "해고예고수당"}],
    "wrong": [{"id": "small", "text": "5명 미만"}],
    "deadlines": ["2027-01-16"],
    "amounts": [],
}


def test_the_scenario_file_is_well_formed():
    scenarios = load_scenarios(Path("data/eval/case_scenarios.jsonl"))
    assert len(scenarios) == 36
    assert sum(s["domain"] == "labor" for s in scenarios) == 15
    # Money lent (M01, M02) and fines or other dispositions (A01, A02).
    assert sum(s["domain"] in ("money", "admin") for s in scenarios) == 4
    assert len({s["id"] for s in scenarios}) == 36
    # A shop lease is not a case the agent takes (ROADMAP R1).
    assert all(s["issue"] is None for s in scenarios if s["domain"] == "commercial_lease")


def test_shop_lease_scenarios_are_answered_without_a_case():
    for scenario in load_scenarios(Path("data/eval/case_scenarios.jsonl")):
        if scenario["domain"] != "commercial_lease":
            continue
        articles = []
        run = simulate(
            scenario,
            extract=lambda message, issue: ({}, None),
            answer=lambda question, facts, named: articles.extend(named) or {"status": "ANSWERED", "answer": "답"},
        )
        assert run["issue"] is None and run["asked"] == [] and run["plan"] == ""
        assert articles and not any(article.startswith("주택임대차보호법") for article in articles)


def test_dates_and_amounts_are_read_in_everyday_forms():
    assert dates_in("2027년 1월 16일까지, 2027-01-16, 1월 10일, 3.5%") == [(2027, 1, 16), (2027, 1, 16), (None, 1, 10)]
    assert amounts_in("보증금 1억 2천만 원 중 2,500,000원과 250만 원, 30일분") == [120000000, 2500000, 2500000]


def test_numbers_not_from_the_facts_are_listed_for_checking():
    check = number_check(SCENARIO, "2026년 6월 1일 입사, 1월 16일까지 신청하세요. 예고수당은 2,000,000원이고 2027-02-01도 보세요.")
    assert check["missing_deadlines"] == []
    assert check["unknown_dates"] == ["2027-02-01"]
    assert check["unknown_amounts"] == [2000000]
    assert number_check(SCENARIO, "기한 안에 신청하세요.")["missing_deadlines"] == ["2027-01-16"]


def test_the_simulated_person_answers_what_is_asked_from_the_facts():
    seen = []
    run = simulate(
        SCENARIO,
        extract=lambda message, issue: ({"dismissal_date": "2026-10-16"}, None),
        answer=lambda question, facts, articles: seen.append(facts) or {"status": "ANSWERED", "answer": "답"},
    )
    assert run["asked"] == ["workplace_size", "start_date", "written_notice"]
    # written_notice is not in the scenario: the person does not know it.
    assert run["facts"]["written_notice"] == "모르겠어요"
    assert run["answer"] == "답" and "사업장 인원: 5명 이상" in seen[0]


def test_a_scenario_passes_only_with_every_action_no_wrong_claim_and_the_deadline():
    judgment = parse_judgment('{"actions": {"remedy": true, "notice_pay": true}, "wrong": {"small": false}}', SCENARIO)
    passed = score(SCENARIO, "2027-01-16까지 구제신청", judgment)
    assert passed["passed"] and passed["all_actions"]
    missing_date = score(SCENARIO, "구제신청하세요", judgment)
    assert missing_date["all_actions"] and not missing_date["passed"]
    withheld = score(SCENARIO, None, None)
    assert not withheld["answered"] and not withheld["all_actions"]
    summary = summarize([passed, missing_date, withheld])
    assert summary["all_actions"] == 2 and summary["passed"] == 1
    assert summary["deadlines_given"] == 1 and summary["deadlines_total"] == 3

