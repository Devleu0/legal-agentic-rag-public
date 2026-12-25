"""Amounts worked out in code: notice pay, severance pay, court stamp fees, late-payment interest.

A model asked for these guesses: given a monthly wage it wrote the wage itself as
thirty days' pay. Each result carries the formula and the assumptions it rests on, so
a person (or labor office) can redo it, and it is labelled an estimate where the
inputs are simplified.

Assumptions, stated with every result:
- A monthly wage of fixed pay for a 40-hour week: 209 paid hours a month (주휴 포함),
  8 hours a day (근로기준법 제2조, 시행령 제6조).
- Severance pay uses the last three months' wages as three times the monthly wage,
  without bonuses or annual-leave pay, which would raise it, and without the
  ordinary-wage floor (근로기준법 제2조 제2항), which may too: amounts err low.
- Court fees and interest rates were checked against article text (chunk store, 국가법령정보센터),
  never memory (D-71). 송달료 is left out: its unit price and number of services sit in a
  대법원 예규 that changes and was not confirmed from an official source.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

MONTHLY_HOURS = 209
DAILY_HOURS = 8


@dataclass
class Amount:
    label: str
    amount: int  # won, rounded down
    formula: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    basis: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "amount": self.amount,
            "formula": list(self.formula),
            "assumptions": list(self.assumptions),
            "basis": self.basis,
        }

    def text(self) -> str:
        return f"{self.label}: 약 {self.amount:,}원 ({' / '.join(self.formula)})"


def _won(value: float) -> str:
    return f"{int(value):,}원"


def daily_ordinary_wage(monthly_wage: int) -> float:
    """통상임금 일급: monthly wage / 209 hours x 8 hours."""
    return monthly_wage / MONTHLY_HOURS * DAILY_HOURS


def notice_pay(monthly_wage: int) -> Amount:
    """해고예고수당: thirty days' ordinary wage (근로기준법 제26조)."""
    daily = daily_ordinary_wage(monthly_wage)
    return Amount(
        "해고예고수당",
        int(daily * 30),
        [
            f"시간급 {_won(monthly_wage / MONTHLY_HOURS)} = 월급 {monthly_wage:,}원 ÷ {MONTHLY_HOURS}시간",
            f"1일 통상임금 {_won(daily)} = 시간급 × {DAILY_HOURS}시간",
            f"30일분 {_won(daily * 30)}",
        ],
        ["월급이 고정급이고 주 40시간(월 209시간, 하루 8시간) 일한 경우로 계산했어요."],
        "근로기준법 제26조",
    )


def severance_pay(monthly_wage: int, start: date, end: date) -> Amount | None:
    """퇴직금: 30 days' average wage per year worked (근로자퇴직급여 보장법 제8조).
    end is the last day worked. None under a year, when there is no severance pay."""
    from legal_agentic_rag.case import add_months, months_through

    days_worked = (end - start).days + 1
    # A year as the plan counts it (issues/severance.py), so the two never disagree: 365 days
    # are one day short of a year that holds a leap day.
    if months_through(start, end)[0] < 12:
        return None

    # 평균임금은 퇴직일(마지막 근무일 다음 날) 전 3개월: last day 6-30 → 4-1~6-30, 91 days.
    leaving = end + timedelta(days=1)
    period_start = add_months(leaving, -3)
    period_days = (leaving - period_start).days
    average = monthly_wage * 3 / period_days
    amount = average * 30 * days_worked / 365
    formula = [
        f"1일 평균임금 {_won(average)} = 3개월 임금 {monthly_wage * 3:,}원 ÷ {period_days}일",
        f"퇴직금 {_won(amount)} = {_won(average)} × 30일 × 재직 {days_worked:,}일 ÷ 365",
    ]
    return Amount(
        "퇴직금(어림)",
        int(amount),
        formula,
        [
            "퇴사 전 3개월 동안 같은 월급을 받았다고 보고 계산했어요.",
            "상여금, 연차수당, 초과근무수당이 있었다면 금액이 더 많아져요.",
            # Not applied: for a fixed monthly wage the daily ordinary wage (÷209×8)
            # is always above the calendar-day average, and whether practice then
            # uses it is for the domain member (C) to confirm. Lower is the safe side.
            "평균임금이 통상임금보다 적으면 통상임금으로 계산해야 해서(근로기준법 제2조 제2항) 실제 금액은 이보다 많을 수 있어요.",
        ],
        "근로자퇴직급여 보장법 제8조",
    )


# --- 인지대 (court stamp fee) -------------------------------------------------------------
# 민사소송 등 인지법 제2조 제1항 (소장): (소송목적의 값 floor, rate per 10,000, added won).
# Checked against the article text (effective 2025-03-01), D-71.
STAMP_BRACKETS = (
    (0, 50, 0),  # under 10,000,000 won: value x 50/10,000
    (10_000_000, 45, 5_000),  # 10,000,000 to under 100,000,000
    (100_000_000, 40, 55_000),  # 100,000,000 to under 1,000,000,000
    (1_000_000_000, 35, 555_000),  # 1,000,000,000 and over
)


def _round_stamp(fee: int) -> int:
    """인지법 제2조 제2항 (제7조 제4항이 지급명령에도 준용): under 1,000 won is 1,000;
    from 1,000 won on, amounts under 100 won are dropped."""
    return 1_000 if fee < 1_000 else fee // 100 * 100


def complaint_stamp(claim: int) -> int:
    """소장 인지액 (인지법 제2조). The 소송목적의 값 of a money claim is the claim amount
    (민사소송 등 인지규칙 제12조 제3호); interest and damages that only ride along
    are not added (민사소송법 제27조 제2항)."""
    _, per_10000, added = [b for b in STAMP_BRACKETS if claim >= b[0]][-1]
    return _round_stamp(claim * per_10000 // 10_000 + added)


def court_fee(claim: int, procedure: str = "payment_order", e_filing: bool = False) -> Amount | None:
    """인지대 for a money claim: 소장 (complaint, also the 소액사건) or 지급명령신청서.
    A payment order pays one tenth of the complaint stamp (제7조 제2항) with the same
    rounding (제7조 제4항). Filing electronically as a registered 전자소송 user pays
    nine tenths (제16조 제1항; 제2항이 제3조~제10조에 준용)."""
    if claim <= 0 or procedure not in ("payment_order", "complaint"):
        return None
    full = complaint_stamp(claim)
    payment_order = _round_stamp(full // 10)
    paper = payment_order if procedure == "payment_order" else full
    e_amount = paper * 9 // 10
    amount = e_amount if e_filing else paper
    formula = [f"소장 인지액 {full:,}원 = 청구금액 {claim:,}원에 법이 정한 구간별 비율을 곱한 값"]
    if procedure == "payment_order":
        formula.append(f"지급명령 인지액 {payment_order:,}원 = 소장 인지액의 10분의 1 (1,000원 미만이면 1,000원)")
    if e_filing:
        formula.append(f"전자소송 인지액 {e_amount:,}원 = {paper:,}원 × 10분의 9")
    else:
        formula.append(f"전자소송으로 내면 {e_amount:,}원 = 종이로 낼 때 {paper:,}원 × 10분의 9")
    assumptions = [
        "청구금액은 원금만 넣어요. 이자나 지연손해금은 소송목적의 값에 넣지 않아요.",
        "인지액은 1,000원 이상이면 100원 미만을 버려요. 전자소송 할인은 별도 끝수 규정이 없어 그대로 곱했으니 실제 납부액은 전자소송 화면에서 확인하세요.",
        "인지액에는 송달료(우편 비용)가 들어 있지 않아요. 송달료는 법원이 정한 금액을 따로 내야 해요.",
    ]
    if procedure == "payment_order":
        assumptions.insert(1, f"이의신청으로 소송이 되면 소장 인지액 {full:,}원에서 이미 낸 {payment_order:,}원을 뺀 차액을 더 내야 해요.")
    return Amount(
        "지급명령 인지대" if procedure == "payment_order" else "소장 인지대",
        amount,
        formula,
        assumptions,
        "민사소송 등 인지법 제2조, 제7조, 제16조",
    )


# --- 지연손해금 (late-payment interest) -----------------------------------------------------
CIVIL_RATE = 5.0  # 민법 제379조: 연 5푼
COMMERCIAL_RATE = 6.0  # 상법 제54조: 연 6분
LITIGATION_RATE = 12.0  # 소송촉진 등에 관한 특례법 제3조제1항 본문의 법정이율에 관한 규정 (2019-06-01 시행)
MAX_CONTRACT_RATE = 20.0  # 이자제한법 제2조제1항의 최고이자율에 관한 규정 (2021-07-07 시행)
NO_CAP_PRINCIPAL = 100_000  # 이자제한법 제2조 제5항: loans under this are outside the cap


def _percent(rate: float) -> str:
    return f"{rate:g}%"


def late_interest(
    principal: int,
    start: date,
    end: date,
    commercial: bool = False,
    agreed_rate: float | None = None,
    service_date: date | None = None,
) -> Amount | None:
    """지연손해금 on a principal. start is the first day interest runs (the day after it
    was due), end the last (the day of payment). Without an agreed rate: the 민법 5% or,
    for a debt from a commercial act, the 상법 6% up to the day the complaint or order
    was served, then the 소촉법 12% from the next day (소촉법 제3조 제1항). With an agreed
    rate: that rate, at least the legal rate (민법 제397조 제1항) and capped at the 이자제한법
    maximum, for the whole span. The 12% is not
    mixed with an agreed rate: how the two meet is left to the court (stated)."""
    if principal <= 0 or end < start:
        return None
    assumptions = ["1년을 365일로, 시작한 날과 끝나는 날을 모두 세어 일수로 계산했어요. 원 미만은 버렸어요."]
    periods: list[tuple[str, date, date, float]] = []  # label, first day, last day, rate
    if agreed_rate is not None:
        if agreed_rate <= 0:
            return None
        rate, label = agreed_rate, "약정이율"
        legal_rate = COMMERCIAL_RATE if commercial else CIVIL_RATE
        if agreed_rate < legal_rate:
            # 민법 제397조 제1항 단서는 약정이율이 법정이율 이상일 때만 적용(대법원 2009. 12. 24. 선고 2009다85342).
            rate, label = legal_rate, "법정이율"
            assumptions.append(
                f"약정이율 {_percent(agreed_rate)}가 법정이율 연 {_percent(legal_rate)}보다 낮아서, 지연손해금은 법정이율 연 {_percent(legal_rate)}로 계산했어요."
            )
        elif principal >= NO_CAP_PRINCIPAL and agreed_rate > MAX_CONTRACT_RATE:
            rate = MAX_CONTRACT_RATE
            assumptions.append(
                f"약정이율 {_percent(agreed_rate)}는 최고이자율 연 {_percent(MAX_CONTRACT_RATE)}를 넘고 넘는 부분은 무효라서, 연 {_percent(MAX_CONTRACT_RATE)}로 계산했어요."
            )
        assumptions.append("최고이자율은 2021년 7월 7일 이후 맺거나 갱신한 돈 빌려준 계약 기준이에요. 그전 계약은 당시 최고이자율이 달라요.")
        assumptions.append("약정이율이 있을 때 소장을 받은 뒤 연 12%와 어떻게 만나는지는 사건마다 달라, 이 계산에는 연 12%를 섞지 않았어요. 법원이나 상담 기관에 확인하세요.")
        periods.append((label, start, end, rate))
        basis = "민법 제397조 제1항, 이자제한법 제2조, 이자제한법 제2조제1항의 최고이자율에 관한 규정"
    else:
        base_rate, base_label = (COMMERCIAL_RATE, "상사법정이율") if commercial else (CIVIL_RATE, "민사법정이율")
        basis = "상법 제54조" if commercial else "민법 제379조"
        if service_date and service_date < end:
            if service_date >= start:
                periods.append((base_label, start, service_date, base_rate))
            periods.append(("소송촉진법 이율", max(start, service_date + timedelta(days=1)), end, LITIGATION_RATE))
            basis += ", 소송촉진 등에 관한 특례법 제3조"
            assumptions.append(
                "연 12%는 판결로 돈을 갚으라고 할 때 소장 또는 이에 준하는 서면이 상대에게 전달된 날의 다음 날부터 붙어요. "
                "상대가 갚을 의무를 다툴 만한 사정이 있으면 법원이 그 범위에서 빼 줄 수 있어요."
            )
        else:
            periods.append((base_label, start, end, base_rate))
            assumptions.append("소장이 상대에게 전달된 날을 알면 그 다음 날부터 연 12%로 바뀌어요. 아직 모르면 비워 두세요.")
        if not commercial:
            assumptions.append("장사나 영업으로 생긴 빚(상행위로 인한 채무)이면 연 6%로 계산해요.")
    total = 0
    formula = []
    for label, first, last, rate in periods:
        days = (last - first).days + 1
        part = int(principal * rate / 100 * days / 365)
        total += part
        formula.append(
            f"{label} 연 {_percent(rate)}, {first.isoformat()}~{last.isoformat()} {days:,}일: "
            f"{principal:,}원 × {_percent(rate)} × {days:,}/365 = {part:,}원"
        )
    if len(periods) > 1:
        formula.append(f"합계 {total:,}원")
    return Amount("지연손해금", total, formula, assumptions, basis)


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def calculate(
    kind: str,
    monthly_wage: int = 0,
    start_date: str | None = None,
    end_date: str | None = None,
    *,
    claim_amount: int | None = None,
    procedure: str = "payment_order",
    e_filing: bool = False,
    principal: int | None = None,
    commercial: bool = False,
    agreed_rate: float | None = None,
    service_date: str | None = None,
) -> Amount | None:
    """POST /calculate: one calculator by name. None when it does not apply."""
    if kind == "court_fee":
        return court_fee(claim_amount or 0, procedure, e_filing)
    if kind == "late_interest":
        if not (start_date and end_date):
            return None
        return late_interest(
            principal or 0, date.fromisoformat(start_date), date.fromisoformat(end_date), commercial, agreed_rate, _day(service_date)
        )
    if monthly_wage <= 0:
        return None
    if kind == "notice_pay":
        return notice_pay(monthly_wage)
    if kind == "severance" and start_date and end_date:
        return severance_pay(monthly_wage, date.fromisoformat(start_date), date.fromisoformat(end_date))
    return None
