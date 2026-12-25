import re

from legal_agentic_rag.plan import RULES, make_plan
from legal_agentic_rag.pushback import PUSHBACKS

TODAY = "2026-10-17"


def says(plan):
    return [card.says for card in plan.pushbacks]


def test_every_issue_with_rules_has_cards_with_a_basis():
    assert set(PUSHBACKS) == set(RULES)
    for issue in RULES:
        plan = make_plan(issue, {}, "", TODAY)
        assert plan.pushbacks, issue
        for card in plan.pushbacks:
            assert card.says and card.reply
            # Every basis names a 법·령 and an article, so a checker can look it up.
            assert re.search(r"(법|령|별표).*제?\d+조|별표", card.basis), (issue, card.basis)


def test_cards_go_out_with_the_plan():
    data = make_plan("deposit_return", {}, "", TODAY).to_dict()
    assert data["pushbacks"][0] == {
        "says": "새 세입자가 들어와야 보증금을 돌려줄 수 있어요.",
        "reply": data["pushbacks"][0]["reply"],
        "basis": "주택임대차보호법 제4조 제2항, 민법 제536조",
    }


def test_a_sale_card_shows_only_when_a_sale_is_said():
    assert not any("팔았" in line for line in says(make_plan("deposit_return", {}, "보증금을 안 줘요", TODAY)))
    assert any("팔았" in line for line in says(make_plan("deposit_return", {}, "집주인이 집을 팔았대요", TODAY)))


def test_a_small_workplace_hears_that_notice_still_applies():
    small = make_plan("dismissal", {"workplace_size": "4명 이하"}, "", TODAY)
    card = next(card for card in small.pushbacks if "5인 미만" in card.says)
    assert "해고예고수당" in card.reply and "구제신청은 할 수 없는 게 맞" in card.reply
    # No written-notice card: 제27조 does not apply to four or fewer.
    assert not any("말로 했으니" in line for line in says(small))

    unknown = make_plan("dismissal", {}, "", TODAY)
    card = next(card for card in unknown.pushbacks if "5인 미만" in card.says)
    assert "상시 근로자 수" in card.reply
    assert any("5명 이상 사업장이라면" in c.reply for c in unknown.pushbacks if "말로 했으니" in c.says)


def test_probation_card_follows_the_question_or_a_short_tenure():
    assert not any("수습" in line for line in says(make_plan("dismissal", {}, "해고당했어요", TODAY)))
    assert any("수습" in line for line in says(make_plan("dismissal", {}, "수습 기간이라며 나가래요", TODAY)))
    short = {"start_date": "2026-09-01", "dismissal_date": "2026-10-15", "workplace_size": "5명 이상"}
    assert any("수습" in line for line in says(make_plan("dismissal", short, "", TODAY)))


def test_no_severance_cards_when_the_rules_find_none_due():
    assert make_plan("severance", {"weekly_hours": "15시간 미만"}, "", TODAY).pushbacks == []
    assert make_plan("severance", {"start_date": "2026-01-02", "end_date": "2026-06-30"}, "", TODAY).pushbacks == []
    assert make_plan("severance", {"start_date": "2024-01-02", "end_date": "2026-06-30"}, "", TODAY).pushbacks


def test_disposition_cards_follow_the_kind():
    fine = says(make_plan("disposition", {"disposition_kind": "과태료"}, "", TODAY))
    other = says(make_plan("disposition", {"disposition_kind": "그 밖의 처분"}, "", TODAY))
    assert any("과태료" in line for line in fine) and not any("행정심판" in line for line in fine)
    assert any("행정심판" in line for line in other) and not any("과태료" in line for line in other)


def test_cards_are_not_given_to_the_answer_model():
    plan = make_plan("deposit_return", {}, "", TODAY)
    assert not any("새 세입자" in line for line in plan.fact_lines())
