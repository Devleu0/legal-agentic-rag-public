"""Which case a person's words open (case.detect_issue, scope.commercial_lease), and the
year a severance claim needs: the wrong routes and the wrong count found on 2026-11-10."""

from datetime import date

from legal_agentic_rag.calculators import severance_pay
from legal_agentic_rag.case import derived_lines, detect_issue
from legal_agentic_rag.plan import make_plan
from legal_agentic_rag.scope import commercial_lease, scope_notice


def _issue(text):
    issue = detect_issue(text)
    return issue.id if issue else None


def test_a_business_named_by_its_trade_is_a_shop_lease_not_a_home():
    for text in (
        "카페를 5년째 운영 중인데 건물주가 재계약을 안 해준대요. 더 있을 수 있나요?",
        "식당 임대차 계약 갱신을 건물주가 거절했어요",
        "미용실 보증금을 건물주가 안 돌려줘요",
        "학원 건물 월세를 건물주가 30% 올려달래요",
        "카페 운영하는데 건물주가 나가라고 해요",
    ):
        assert _issue(text) is None, text
        assert commercial_lease(text), text
        assert scope_notice(text)["area"] == "commercial_lease", text


def test_working_at_or_living_above_a_business_is_not_a_shop_lease():
    assert _issue("식당에서 2년 일했는데 사장님이 내일부터 나오지 말래요") == "dismissal"
    assert _issue("카페 알바비를 못 받았어요") == "unpaid_wages"
    assert not commercial_lease("카페 알바 근로계약서를 안 써 줬어요")
    assert _issue("1층이 카페인 빌라 2층에 사는데 집주인이 보증금을 안 줘요") == "deposit_return"


def test_everyday_words_open_a_lease_case_only_where_a_lease_is_named():
    assert _issue("친구한테 빌려준 돈 500만원을 못 돌려받고 있어요") == "money_claim"
    assert _issue("사장님이 내일부터 나가라고 했어요") is None
    assert _issue("회사에서 나가라는데 퇴직금은요") == "severance"
    for text in (
        "운전면허 갱신을 깜빡했어요",
        "비자 갱신이 거절됐어요",
        "헬스장 환불금을 돌려받고 싶어요",
        "중고거래 사기를 당했는데 돈을 돌려받을 수 있나요",
    ):
        assert _issue(text) is None, text


def test_lease_questions_still_open_their_case():
    assert _issue("집주인이 보증금을 안 돌려줘요") == "deposit_return"
    assert _issue("전세 계약이 끝났는데 전세금을 못 돌려받고 있어요") == "deposit_return"
    assert _issue("집주인이 나가라고 해요. 더 살 수 있나요?") == "renewal"
    assert _issue("계약 갱신을 거절당했어요. 2년 살았어요") == "renewal"
    assert _issue("원룸 월세 계약이 끝나는데 더 살고 싶어요") == "renewal"


def _severance(start, end):
    facts = {"start_date": start, "end_date": end, "weekly_hours": "15시간 이상", "monthly_wage": "3000000"}
    plan = make_plan("severance", facts, today="2026-11-10")
    amount = severance_pay(3_000_000, date.fromisoformat(start), date.fromisoformat(end))
    return plan, amount, derived_lines(facts, "2026-11-10")[0]


def test_exactly_one_year_worked_is_a_year_for_the_plan_the_amount_and_the_fact_line():
    for start, end in (("2025-01-01", "2025-12-31"), ("2024-01-01", "2024-12-31"), ("2025-03-15", "2026-03-14")):
        plan, amount, line = _severance(start, end)
        assert "퇴직금을 받을 수 있습니다" in plan.diagnosis[0], (start, end)
        assert amount is not None and plan.steps, (start, end)
        assert "12개월 0일" in line and "1년 이상" in line, (start, end)


def test_a_day_short_of_a_year_is_not_one_for_any_of_them():
    # 2024 holds a leap day: 365 days from 2024-01-01 end on 12-30, a day short.
    for start, end in (("2025-01-01", "2025-12-30"), ("2024-01-01", "2024-12-30")):
        plan, amount, line = _severance(start, end)
        assert "1년 미만" in plan.diagnosis[0] and not plan.steps, (start, end)
        assert amount is None, (start, end)
        assert "11개월 30일" in line and "1년 미만" in line, (start, end)


def test_home_situations():
    """Each situation card on the first screen (web/src/components/Home.tsx) opens its
    case by keywords alone, so a click goes to the case's questions, not a general answer."""
    import re
    from pathlib import Path

    home = Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "Home.tsx"
    messages = re.findall(r"message: '([^']+)'", home.read_text(encoding="utf-8"))
    assert [_issue(message) for message in messages] == [
        "deposit_return", "renewal", "dismissal", "unpaid_wages", "severance", "money_claim", "disposition",
    ]


def test_asking_what_help_a_fraud_victim_gets_is_not_a_criminal_matter():
    for text in (
        "전세사기 피해자로 인정받으면 어떤 지원을 받나요?",
        "전세사기 피해 지원 제도가 있나요?",
    ):
        assert scope_notice(text)["area"] != "criminal", text
    for text in (
        "전세사기를 당했는데 집주인을 고소하고 싶어요",
        "전세사기 피해자인데 처벌받게 하려면 어떻게 하나요?",
        "중고거래 사기를 당했어요",
    ):
        assert scope_notice(text)["area"] == "criminal", text
