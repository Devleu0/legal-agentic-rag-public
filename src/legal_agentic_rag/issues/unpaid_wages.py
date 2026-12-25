"""임금 체불 (unpaid_wages): wages not paid, during the job or after leaving it. The petition
draft is documents.wage_petition, which severance pay uses too.
"""

from datetime import date

from legal_agentic_rag.documents import Document, wage_petition
from legal_agentic_rag.issues.common import LABOR_OFFICE, Facts, Issue, Plan, Pushback, Step, _amount, money_steps

ISSUE = Issue("unpaid_wages", "labor", "임금 체불",
              ("체불", "월급을 안", "월급 안", "임금을 안", "급여를 안", "알바비", "월급이 밀", "임금이 밀"),
              ("still_employed", "unpaid_amount", "workplace_size"),
              ("근로기준법 제36조", "근로기준법 제43조"))

# How the model that names a message's issue reads this one (case.CLASSIFY_PROMPT).
CLASSIFY_HINT = "일한 돈(월급·알바비·임금)을 못 받음"

# Asked next beside the answer (guide.FOLLOW_UPS): written by hand, naming no issue keyword.
FOLLOW_UPS = (
    "밀린 월급에 지연이자도 붙나요?",
    "회사가 망하면 밀린 월급을 나라에서 대신 받을 수 있나요?",
    "밀린 월급을 받을 권리는 언제까지 남아 있나요?",
)


def rule(f: Facts) -> Plan:
    plan = Plan(articles=["근로기준법 제36조", "근로기준법 제43조", "근로기준법 제49조", "근로기준법 제37조"])
    employed = f.get("still_employed")
    if employed != "네":
        plan.diagnosis.append(
            ("퇴직했다면 " if employed is None else "")
            + "회사는 퇴직 후 14일 안에 임금 등 모든 금품을 지급해야 합니다(근로기준법 제36조). "
            "그 뒤로는 연 20%의 지연이자가 붙습니다(근로기준법 제37조)."
        )
    if employed != "아니요":
        plan.diagnosis.append("임금은 매월 1회 이상 정해진 날에 전액 지급해야 합니다(근로기준법 제43조).")
    if f.get("workplace_size") == "4명 이하":
        plan.diagnosis.append("4명 이하 사업장에도 임금 지급 규정(근로기준법 제36조, 제43조)과 진정은 똑같이 적용됩니다.")
    plan.diagnosis.append("임금을 받을 권리는 3년이 지나면 시효로 사라집니다(근로기준법 제49조). 받기로 한 날부터 3년이 지나지 않았는지 확인하세요.")
    plan.steps.append(Step(
        f"{LABOR_OFFICE}에 임금체불 진정을 하세요. 재직 중이어도, 사업장 규모와 관계없이 할 수 있습니다.",
        "근로기준법 제104조",
        agencies=("moel",),
    ))
    plan.steps += money_steps(_amount(f, "unpaid_amount"), "진정으로 해결되지 않으면 ")
    plan.steps.append(Step(
        "회사가 지급할 능력이 없으면, 체불임금 확인을 받아 국가가 대신 주는 대지급금을 신청할 수 있는지 알아보세요.",
        "임금채권보장법 제7조",
        agencies=("comwel",),
    ))
    return plan


def pushbacks(f: Facts) -> list[Pushback]:
    cards = [
        Pushback(
            "회사 사정이 어려우니 월급은 나중에 줄게요.",
            "회사 사정과 관계없이 임금은 정해진 날에 전액 줘야 하고, 그만뒀다면 14일 안에 다 줘야 합니다. "
            "기다려 주더라도 받을 금액과 날짜를 문자로 남겨 두세요.",
            "근로기준법 제43조, 제36조",
        ),
        Pushback(
            "갑자기 그만둬서 손해 봤으니 월급에서 빼고 줄게요.",
            "임금은 전액 줘야 해서, 회사가 손해를 봤다는 이유로 마음대로 빼고 줄 수 없습니다. "
            "회사가 손해를 따지려면 따로 청구해야 하고, 미리 정한 위약금이나 손해배상 약정은 무효예요.",
            "근로기준법 제43조 제1항, 제20조",
        ),
    ]
    if f.get("workplace_size") != "5명 이상":
        cards.append(Pushback(
            "5인 미만 사업장이라 노동청에 신고해도 소용없어요.",
            "임금을 제때 전액 줘야 하는 규정과 노동청 진정은 사업장 규모와 관계없이 똑같이 적용됩니다.",
            "근로기준법 제36조, 제43조, 제104조",
        ))
    return cards


def drafts(facts: dict[str, str], today: date) -> list[Document]:
    return [wage_petition(facts, "unpaid_wages", today)]
