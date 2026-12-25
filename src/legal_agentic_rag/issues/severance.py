"""퇴직금 (severance): whether severance pay is due (a year of service, 15 hours a week) and
how to claim it. The amount is calculators.severance_pay; the petition draft is
documents.wage_petition, shared with unpaid wages.
"""

from datetime import date

from legal_agentic_rag.calculators import severance_pay
from legal_agentic_rag.documents import Document, _known, wage_petition
from legal_agentic_rag.issues.common import LABOR_OFFICE, Facts, Issue, Plan, Pushback, Step, money_steps

ISSUE = Issue("severance", "labor", "퇴직금",
              ("퇴직금",),
              ("start_date", "end_date", "weekly_hours", "monthly_wage"),
              ("근로자퇴직급여 보장법 제4조", "근로자퇴직급여 보장법 제8조", "근로자퇴직급여 보장법 제9조"))

# How the model that names a message's issue reads this one (case.CLASSIFY_PROMPT).
CLASSIFY_HINT = "퇴직금을 받을 수 있는지, 퇴직금을 못 받음"

# Asked next beside the answer (guide.FOLLOW_UPS): written by hand, naming no issue keyword.
FOLLOW_UPS = (
    "퇴직급여는 퇴사 후 언제까지 줘야 하나요?",
    "퇴직급여는 어떤 임금을 기준으로 계산하나요?",
    "회사가 망하면 퇴직급여를 나라에서 대신 받을 수 있나요?",
)


def rule(f: Facts) -> Plan:
    plan = Plan(articles=["근로자퇴직급여 보장법 제4조", "근로자퇴직급여 보장법 제8조", "근로자퇴직급여 보장법 제9조"])
    months = f.months_worked("start_date", "end_date", through=True)
    hours = f.get("weekly_hours")
    if hours == "15시간 미만":
        plan.diagnosis.append("4주 평균 1주 소정근로시간이 15시간 미만이면 퇴직금 대상이 아닙니다(근로자퇴직급여 보장법 제4조 제1항 단서).")
        return plan
    if months is not None and months < 12:
        plan.diagnosis.append("계속 근로 기간이 1년 미만이라 퇴직금 대상이 아닙니다(근로자퇴직급여 보장법 제4조 제1항 단서).")
        return plan
    if months is not None and hours == "15시간 이상":
        plan.diagnosis.append("계속 근로 1년 이상, 주 15시간 이상이라 퇴직금을 받을 수 있습니다(근로자퇴직급여 보장법 제4조).")
    else:
        plan.diagnosis.append("계속 근로 1년 이상이고 4주 평균 주 15시간 이상 일했다면 퇴직금을 받을 수 있습니다(근로자퇴직급여 보장법 제4조).")
    plan.diagnosis.append(
        "퇴직금은 계속 근로 1년에 대해 30일분 이상의 평균임금입니다(근로자퇴직급여 보장법 제8조). "
        "평균임금은 퇴직 전 3개월 동안 받은 임금 총액을 그 기간의 날수로 나눈 금액입니다(근로기준법 제2조)."
    )
    ended, started = f.day("end_date"), f.day("start_date")
    if started and ended:
        amount = severance_pay(f.wage(), started, ended) if f.wage() else None
        plan.steps.append(Step(
            "퇴직금을 계산해 보세요. "
            + (f"월급 {f.wage():,}원이면 약 {amount.amount:,}원입니다(상여금 등이 있으면 더 많아요)." if amount else "월급을 넣으면 금액을 어림해 드려요."),
            "근로자퇴직급여 보장법 제8조",
            calculator={"kind": "severance", "start_date": started.isoformat(), "end_date": ended.isoformat()},
            amount=amount.to_dict() if amount else None,
        ))
    if ended and (f.today - ended).days > 14:
        plan.diagnosis.append("퇴직 후 14일이 지났습니다. 그때까지 퇴직금을 주지 않았다면 법 위반입니다(근로자퇴직급여 보장법 제9조).")
    plan.steps.append(Step(
        f"퇴직 후 14일 안에 퇴직금을 받지 못하면 {LABOR_OFFICE}에 진정하세요.",
        "근로자퇴직급여 보장법 제9조",
        agencies=("moel",),
    ))
    plan.steps += money_steps(amount.amount if started and ended and amount else None, "진정으로 해결되지 않으면 ")
    return plan


def pushbacks(f: Facts) -> list[Pushback]:
    months = f.months_worked("start_date", "end_date", through=True)
    if f.get("weekly_hours") == "15시간 미만" or (months is not None and months < 12):
        return []  # the rules already found no severance pay; nothing to answer back
    return [
        Pushback(
            "알바라서 퇴직금은 없어요.",
            "아르바이트, 계약직 같은 이름과 관계없이 1년 이상 일하고 4주 평균 주 15시간 이상 일했다면 퇴직금 대상입니다.",
            "근로자퇴직급여 보장법 제4조",
        ),
        Pushback(
            "월급에 퇴직금이 다 들어 있었어요.",
            "퇴직금은 그만둘 때 생기는 돈이라, 매달 월급에 나눠 준다는 약정은 원칙적으로 퇴직금을 준 것으로 인정되지 않습니다(대법원 판례). "
            "다만 회사가 그동안 준 돈을 돌려 달라고 다툴 수 있으니 급여 명세를 챙겨 상담하세요.",
            "근로자퇴직급여 보장법 제8조",
        ),
        Pushback(
            "프리랜서(3.3%) 계약이라 퇴직금이 없어요.",
            "계약서 이름이 아니라 실제로 일한 방식으로 근로자인지 판단합니다. 출퇴근 시간과 업무를 회사가 정하고 지시했다면 "
            "근로자로 인정될 수 있어요. 근무 지시 문자, 근무표를 모아 두세요.",
            "근로기준법 제2조 제1항 제1호",
        ),
    ]


def drafts(facts: dict[str, str], today: date) -> list[Document]:
    if _known(facts, "weekly_hours") == "15시간 미만":
        return []
    start, end = _known(facts, "start_date"), _known(facts, "end_date")
    # No petition for pay that is not owed: under a year there is no severance pay.
    # Counted as the rule and the calculator count a year, so a span holding Feb 29 agrees.
    from legal_agentic_rag.case import months_through

    if start and end and months_through(date.fromisoformat(start), date.fromisoformat(end))[0] < 12:
        return []
    return [wage_petition(facts, "severance", today)]
