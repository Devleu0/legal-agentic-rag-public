from datetime import date

from legal_agentic_rag.calculators import calculate, notice_pay, severance_pay
from legal_agentic_rag.plan import make_plan


def test_notice_pay_is_thirty_days_of_ordinary_wage():
    # 2,090,000원 / 209시간 = 시간급 10,000원 → 일급 80,000원 → 30일분 2,400,000원.
    amount = notice_pay(2_090_000)
    assert amount.amount == 2_400_000
    assert "209" in amount.formula[0] and amount.basis == "근로기준법 제26조"


def test_severance_pay_is_thirty_days_of_average_wage_per_year():
    # 3개월(2026-06-30~09-30, 92일) 임금 9,000,000원 → 1일 평균 97,826원.
    amount = severance_pay(3_000_000, date(2023, 10, 1), date(2026, 9, 30))
    assert amount.amount == int(9_000_000 / 92 * 30 * 1096 / 365)
    assert severance_pay(3_000_000, date(2025, 11, 3), date(2026, 10, 2)) is None  # under a year


def test_average_wage_period_is_the_three_months_before_the_day_of_leaving():
    # 마지막 근무일 6-30이면 퇴직일은 7-1, 그 전 3개월은 4-1~6-30의 91일(92일이 아님).
    amount = severance_pay(3_000_000, date(2025, 7, 1), date(2026, 6, 30))
    assert "÷ 91일" in amount.formula[0]


def test_no_severance_petition_when_the_year_is_not_full():
    from legal_agentic_rag.issues import severance

    # 2023-03-01~2024-02-28 holds 2024-02-29's year boundary: 365 days but not twelve months.
    facts = {"start_date": "2023-03-01", "end_date": "2024-02-28", "weekly_hours": "15시간 이상"}
    assert severance_pay(3_000_000, date(2023, 3, 1), date(2024, 2, 28)) is None
    assert severance.drafts(facts, date(2026, 12, 8)) == []


def test_severance_estimate_errs_low_and_says_so():
    amount = severance_pay(2_090_000, date(2025, 1, 1), date(2025, 12, 31))
    assert amount.amount < 2_090_000 * 30 / 26  # not raised to the ordinary-wage floor
    assert any("제2조 제2항" in line for line in amount.assumptions)


def test_calculate_by_name():
    assert calculate("notice_pay", 2_090_000).amount == 2_400_000
    assert calculate("severance", 3_000_000) is None  # dates needed
    assert calculate("notice_pay", 0) is None


def test_steps_carry_amounts_when_the_wage_is_known():
    facts = {"workplace_size": "5명 이상", "start_date": "2026-06-01", "dismissal_date": "2026-10-16", "monthly_wage": "2090000"}
    step = make_plan("dismissal", facts, today="2026-10-17").steps[-1]
    assert step.calculator == {"kind": "notice_pay"}
    assert step.amount["amount"] == 2_400_000 and "약 2,400,000원" in step.text
    without = make_plan("dismissal", {**facts, "monthly_wage": "모르겠어요"}, today="2026-10-17").steps[-1]
    assert without.amount is None and without.calculator == {"kind": "notice_pay"}
    severance = make_plan("severance", {"start_date": "2025-09-01", "end_date": "2026-09-30", "weekly_hours": "15시간 이상"}, today="2026-10-17")
    assert severance.steps[0].calculator == {"kind": "severance", "start_date": "2025-09-01", "end_date": "2026-09-30"}
