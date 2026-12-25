"""계약 갱신 (renewal): staying on in a home when the lease ends, the landlord's refusal and
the rent raised on renewal. No draft of its own.
"""

from datetime import date

from legal_agentic_rag.documents import Document
from legal_agentic_rag.issues.common import Facts, Issue, Plan, Pushback, Step, _add_months

ISSUE = Issue("renewal", "lease", "계약 갱신",
              ("갱신", "재계약", "나가라", "계약 연장", "더 살"),
              ("contract_end", "renewal_used"),
              ("주택임대차보호법 제6조의3", "주택임대차보호법 제6조", "주택임대차보호법 제4조"))

# How the model that names a message's issue reads this one (case.CLASSIFY_PROMPT).
CLASSIFY_HINT = "임대차 계약을 더 살 수 있는지, 집주인이 나가라고 함, 재계약·임대료 인상, 계약 만료 후 계속 살거나 이사하려 함, 집주인 실거주 핑계"

# Asked next beside the answer (guide.FOLLOW_UPS): written by hand, naming no issue keyword.
FOLLOW_UPS = (
    "임대인이 실제로 들어와 살겠다며 거절하면 어떻게 되나요?",
    "집주인이 월세를 올려 달라고 하면 얼마까지 올릴 수 있나요?",
    "세입자가 계약 기간 중에 먼저 나가고 싶으면 어떻게 하나요?",
)


def rule(f: Facts) -> Plan:
    plan = Plan(articles=["주택임대차보호법 제6조의3", "주택임대차보호법 제6조", "주택임대차보호법 제7조"])
    end = f.day("contract_end")
    used = f.get("renewal_used")
    if f.says("실거주", "직접 들어와", "직접 산다", "직접 살", "다른 사람에게 세", "다른 사람한테 세", "다른 세입자"):
        plan.diagnosis.append(
            "집주인이 실거주를 이유로 갱신을 거절해 놓고, 갱신됐을 기간 안에 정당한 사유 없이 다른 사람에게 임대했다면 "
            "세입자의 손해를 배상해야 합니다(주택임대차보호법 제6조의3 제5항). 배상액은 법에 정한 방식으로 정할 수 있습니다(제6조의3 제6항)."
        )
        plan.steps.append(Step(
            "새 세입자가 들어왔다는 증거를 모아 집주인에게 손해배상을 청구하세요. 합의가 안 되면 주택임대차분쟁조정위원회 조정이나 소송을 쓸 수 있습니다.",
            "주택임대차보호법 제6조의3 제5항, 제14조",
            agencies=("klac",),
        ))
        return plan
    if end is None:
        plan.diagnosis.append(
            "계약 만료 6개월 전부터 2개월 전까지 집주인에게 계약갱신을 요구할 수 있습니다(주택임대차보호법 제6조의3). "
            "정확한 종료일을 알아야 기한을 계산할 수 있습니다."
        )
        return plan
    window_start, window_end = _add_months(end, -6), _add_months(end, -2)
    if end <= f.today:
        if f.says("계속 살", "그냥 살", "아무 말", "말이 없"):
            plan.diagnosis.append(
                "만료 6개월 전부터 2개월 전 사이에 집주인이 갱신 거절을 알리지 않았다면 같은 조건으로 묵시적으로 갱신되었고, "
                f"갱신된 기간은 2년({_add_months(end, 24).isoformat()}까지)으로 봅니다(주택임대차보호법 제6조)."
            )
            plan.steps.append(Step(
                "이사하려면 언제든 집주인에게 계약 해지를 통지할 수 있습니다. 집주인이 통지를 받은 날부터 3개월이 지나면 해지되고, 그때 보증금을 돌려받습니다.",
                "주택임대차보호법 제6조의2",
                f"오늘 통지하면 {_add_months(f.today, 3).isoformat()}에 해지",
            ))
        return plan
    if used == "네":
        plan.diagnosis.append("계약갱신요구권은 한 번만 쓸 수 있어 다시 쓸 수 없습니다(주택임대차보호법 제6조의3 제2항).")
        plan.diagnosis.append(
            f"다만 집주인이 만료 6개월 전부터 2개월 전까지({window_start.isoformat()}~{window_end.isoformat()}) 갱신 거절이나 조건 변경을 "
            "알리지 않으면 같은 조건으로 묵시적으로 갱신됩니다(주택임대차보호법 제6조)."
        )
        return plan
    if f.today <= window_end:
        condition = "" if used == "아니요" else "전에 쓴 적이 없다면 "
        plan.steps.append(Step(
            f"{condition}만료 6개월 전부터 2개월 전까지 집주인에게 계약갱신을 요구하세요. 문자·내용증명처럼 기록이 남는 방법으로 하세요.",
            "주택임대차보호법 제6조의3",
            f"{window_start.isoformat()}부터 {window_end.isoformat()} 전까지 (남은 날 {(window_end - f.today).days}일)",
        ))
        plan.diagnosis.append(
            "집주인은 본인이나 직계가족의 실제 거주, 2기 이상의 차임 연체처럼 법에 정한 사유가 있어야만 갱신을 거절할 수 있습니다"
            "(주택임대차보호법 제6조의3 제1항)."
        )
        plan.diagnosis.append("갱신할 때 차임이나 보증금은 5%를 넘게 올릴 수 없습니다(주택임대차보호법 제7조 제2항). 갱신된 계약 기간은 2년입니다.")
    else:
        plan.diagnosis.append(f"갱신을 요구할 수 있는 기간(만료 2개월 전, {window_end.isoformat()})은 지났습니다.")
        plan.diagnosis.append(
            "집주인도 만료 6개월 전부터 2개월 전 사이에 갱신 거절을 알려야 합니다. 그 기간에 알리지 않았다면 계약은 같은 조건으로 "
            "묵시적으로 갱신되어, 지금 나가지 않아도 됩니다(주택임대차보호법 제6조 제1항). 이때 세입자는 언제든 해지를 통지할 수 있고, "
            "3개월 뒤 효력이 생깁니다(제6조의2)."
        )
    return plan


def pushbacks(f: Facts) -> list[Pushback]:
    return [
        Pushback(
            "집을 팔 거라서 계약 갱신은 안 돼요.",
            "집을 판다는 것만으로는 법에 정한 갱신 거절 사유가 아닙니다. 거절은 집주인이나 그 가족이 실제로 들어와 살 때, "
            "월세를 2번 이상 밀렸을 때처럼 법에 적힌 경우에만 할 수 있어요. 다만 새 집주인이 직접 살려는 경우는 판단이 갈리니 상담하세요.",
            "주택임대차보호법 제6조의3 제1항",
        ),
        Pushback(
            "갱신하려면 보증금(월세)을 10% 올려 주세요.",
            "갱신할 때 보증금이나 월세는 5%를 넘게 올릴 수 없습니다. 지역 조례로 더 낮은 상한을 정했을 수도 있어요.",
            "주택임대차보호법 제7조 제2항",
        ),
        Pushback(
            "제가 직접 들어가 살 거라 갱신은 못 해 줘요.",
            "실제로 들어와 사는 것은 거절 사유가 맞습니다. 하지만 갱신됐을 기간(2년) 안에 정당한 사유 없이 다른 사람에게 세를 주면 "
            "세입자의 손해를 배상해야 해요. 나중을 위해 거절 문자를 남겨 두세요.",
            "주택임대차보호법 제6조의3 제1항 제8호, 제5항",
        ),
        Pushback(
            "갱신했으니 2년은 꼭 채우고 나가야 해요.",
            "갱신요구권으로 갱신된 계약은 세입자가 언제든 해지를 알릴 수 있고, 집주인이 받은 날부터 3개월 뒤에 끝납니다.",
            "주택임대차보호법 제6조의3 제4항, 제6조의2",
        ),
    ]


def drafts(facts: dict[str, str], today: date) -> list[Document]:
    return []
