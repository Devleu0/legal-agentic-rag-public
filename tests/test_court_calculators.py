from datetime import date

from legal_agentic_rag.calculators import calculate, complaint_stamp, court_fee, late_interest
from legal_agentic_rag.issues.common import money_steps


def test_complaint_stamp_brackets_and_rounding():
    assert complaint_stamp(500_000) == 2_500  # 인지법 제2조 제1항 제1호
    assert complaint_stamp(100_000) == 1_000  # 500원 -> 1,000원 (제2조 제2항)
    assert complaint_stamp(9_999_999) == 49_900  # 49,999원 -> 100원 미만 버림
    assert complaint_stamp(10_000_000) == 50_000  # 제2호: 45/10,000 + 5,000
    assert complaint_stamp(100_000_000) == 455_000  # 제3호: 40/10,000 + 55,000
    assert complaint_stamp(1_000_000_000) == 4_055_000  # 제4호: 35/10,000 + 555,000


def test_court_fee_payment_order_is_a_tenth_and_e_filing_nine_tenths():
    order = court_fee(10_000_000)
    assert order.amount == 5_000 and "50,000" in order.formula[0]
    assert court_fee(500_000).amount == 1_000  # 250원 -> 1,000원 (제7조 제4항)
    assert court_fee(10_000_000, "complaint").amount == 50_000
    assert court_fee(10_000_000, "payment_order", e_filing=True).amount == 4_500
    assert court_fee(10_000_000, "complaint", e_filing=True).amount == 45_000
    assert any("50,000" in line and "5,000" in line for line in order.assumptions)  # 제7조 제3항 차액
    assert court_fee(0) is None and court_fee(1_000, "other") is None


def test_late_interest_splits_at_service_date():
    # 2025-01-01~06-30 (181일) 5%, 07-01~12-31 (184일) 12%.
    both = late_interest(10_000_000, date(2025, 1, 1), date(2025, 12, 31), service_date=date(2025, 6, 30))
    assert both.amount == int(10_000_000 * 0.05 * 181 / 365) + int(10_000_000 * 0.12 * 184 / 365)
    assert len(both.formula) == 3 and "소송촉진 등에 관한 특례법 제3조" in both.basis
    civil = late_interest(10_000_000, date(2025, 1, 1), date(2025, 12, 31))
    assert civil.amount == 500_000 and civil.basis == "민법 제379조"
    commercial = late_interest(10_000_000, date(2025, 1, 1), date(2025, 12, 31), commercial=True)
    assert commercial.amount == 600_000 and commercial.basis == "상법 제54조"
    # Served before the interest starts: the whole span is at 12%.
    early = late_interest(1_000_000, date(2025, 3, 1), date(2025, 3, 10), service_date=date(2025, 2, 1))
    assert early.amount == int(1_000_000 * 0.12 * 10 / 365) and len(early.formula) == 1
    assert late_interest(1_000_000, date(2025, 3, 2), date(2025, 3, 1)) is None


def test_late_interest_agreed_rate_is_capped_at_the_legal_maximum():
    capped = late_interest(10_000_000, date(2025, 1, 1), date(2025, 12, 31), agreed_rate=30)
    assert capped.amount == 2_000_000 and any("20%" in line for line in capped.assumptions)
    assert late_interest(10_000_000, date(2025, 1, 1), date(2025, 12, 31), agreed_rate=15).amount == 1_500_000
    # 이자제한법 제2조 제5항: under 100,000 won the cap does not apply.
    assert late_interest(99_999, date(2025, 1, 1), date(2025, 12, 31), agreed_rate=30).amount == int(99_999 * 0.3)


def test_late_interest_agreed_rate_below_the_legal_rate_uses_the_legal_rate():
    # 민법 제397조 제1항 단서는 약정이율이 법정이율 이상일 때만(대법원 2009다85342).
    low = late_interest(10_000_000, date(2025, 1, 1), date(2025, 12, 31), agreed_rate=2)
    assert low.amount == 500_000 and "민법 제397조" in low.basis
    assert any("법정이율 연 5%" in line for line in low.assumptions)
    assert late_interest(10_000_000, date(2025, 1, 1), date(2025, 12, 31), commercial=True, agreed_rate=5).amount == 600_000


def test_calculate_routes_the_new_kinds():
    assert calculate("court_fee", claim_amount=10_000_000).amount == 5_000
    assert calculate("court_fee") is None
    assert calculate("late_interest", principal=1_000_000, start_date="2025-01-01", end_date="2025-12-31").amount == 50_000
    assert calculate("late_interest", principal=1_000_000) is None


def test_money_steps_carry_the_fee_when_the_amount_is_known():
    known = money_steps(10_000_000)
    assert known[0].amount["amount"] == 5_000 and known[0].calculator is None
    assert known[1].calculator == {"kind": "late_interest"}
    unknown = money_steps(None)
    assert unknown[0].amount is None and unknown[0].calculator == {"kind": "court_fee"}
