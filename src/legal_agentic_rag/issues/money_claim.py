"""빌려준 돈 받기 (money_claim): money lent to a person and not paid back. Its court steps
(지급명령, 소액사건, 강제집행) are the ones every money claim shares (common.money_steps).
"""

from datetime import date

from legal_agentic_rag.documents import Document, _day, _known, _won
from legal_agentic_rag.issues.common import Facts, Issue, Plan, Pushback, Step, _add_months, _amount, money_steps

ISSUE = Issue("money_claim", "money", "빌려준 돈 받기",
              # Words of the one who lent: "대출금을 안 갚으면" is the borrower's question.
              ("빌려준", "빌려 준", "빌려줬", "빌려 줬", "꿔준", "꿔 준", "꿔줬", "차용증", "대여금"),
              ("due_date", "claim_amount", "has_proof"),
              ("민법 제603조", "민법 제387조", "민법 제162조", "민사소송법 제462조"))

# How the model that names a message's issue reads this one (case.CLASSIFY_PROMPT).
CLASSIFY_HINT = "개인에게 빌려준 돈을 돌려받지 못함 (임금·보증금·퇴직금은 위 쟁점)"

# Asked next beside the answer (guide.FOLLOW_UPS): written by hand, naming no issue keyword.
FOLLOW_UPS = (
    "지급명령은 어떻게 신청하나요?",
    "갚기로 한 날이 지나면 이자도 받을 수 있나요?",
    "돈을 받을 권리는 언제까지 남아 있나요?",
)


def rule(f: Facts) -> Plan:
    plan = Plan(articles=["민법 제603조", "민법 제387조", "민법 제162조", "민사소송법 제462조", "민사소송법 제470조"])
    due = f.day("due_date")
    if due is None:
        plan.diagnosis.append(
            "갚기로 한 날을 정하지 않았다면 적당한 기간을 정해 먼저 돌려 달라고 요구(최고)해야 하고, "
            "그 기간이 지나야 갚으라고 청구할 수 있습니다(민법 제603조 제2항)."
        )
    elif due > f.today:
        plan.diagnosis.append(
            f"갚기로 한 날({due.isoformat()})이 아직 오지 않았습니다. 그날까지는 돌려 달라고 강제할 수 없습니다(민법 제603조 제1항)."
        )
    else:
        plan.diagnosis.append(
            f"갚기로 한 날({due.isoformat()})이 지나, 상대방은 그날부터 늦게 갚는 책임(지연손해금)을 집니다(민법 제387조 제1항)."
        )
        expires = _add_months(due, 120)
        plan.diagnosis.append(
            f"빌려준 돈을 받을 권리는 갚기로 한 날부터 10년 동안 행사하지 않으면 시효로 사라집니다(민법 제162조 제1항). "
            f"계산하면 {expires.isoformat()}까지입니다. 장사(상행위)로 생긴 돈이라면 5년입니다(상법 제64조)."
        )
        if expires < f.today:
            # Due 2015-01-01, asked in 2026: the date was given and the person sent on to
            # 내용증명 and 지급명령 with no word that the claim may be gone.
            plan.diagnosis.append(
                f"오늘({f.today.isoformat()}) 기준으로 그 10년이 이미 지났습니다. 그동안 소송·지급명령·압류를 했거나 "
                "상대방이 빚을 인정(일부 갚기, 갚겠다는 약속)한 적이 있으면 시효가 다시 시작되어 아직 남아 있을 수 있습니다"
                "(민법 제168조). 그런 일이 없었다면 상대방이 시효를 주장할 수 있으니, 절차를 밟기 전에 법률 상담으로 먼저 확인하세요."
            )
    if f.get("has_proof") != "네":
        plan.steps.append(Step(
            "차용증이 없어도 계좌 이체 내역, 문자·메신저 대화, 녹음처럼 빌려준 사실과 갚기로 한 약속을 보여 주는 자료를 모아 두세요. "
            "지급명령과 소송에서 증거가 됩니다."
        ))
    plan.steps.append(Step("상대방에게 갚을 돈과 기한을 적어 내용증명으로 요구하세요. 나중에 지급명령이나 소송에서 증거가 됩니다."))
    plan.steps += money_steps(_amount(f, "claim_amount"), "그래도 갚지 않으면 ")
    return plan


def pushbacks(f: Facts) -> list[Pushback]:
    cards = []
    if f.get("has_proof") != "네":
        cards.append(Pushback(
            "차용증도 안 썼는데 무슨 빌린 돈이에요.",
            "돈을 빌려주는 약속은 차용증이 없어도 성립합니다. 계좌 이체 내역, 갚겠다는 문자나 녹음으로 빌려준 사실을 보여 줄 수 있어요.",
            "민법 제598조",
        ))
    cards += [
        Pushback(
            "그건 그냥 준 돈이잖아요.",
            "준 돈인지 빌려준 돈인지는 주고받은 말과 자료로 판단합니다. \"언제까지 갚을게\" 같은 문자, 일부를 갚은 기록이 있으면 빌려준 돈이라는 증거가 돼요.",
            "민법 제598조",
        ),
        Pushback(
            "지금 돈이 없어서 못 갚아요.",
            "돈이 없다는 것은 갚지 않아도 되는 이유가 아닙니다. 지급명령이나 판결을 받아 두면 그때부터 10년 동안 권리가 유지되고, "
            "나중에 재산이 생기면 압류할 수 있어요.",
            "민법 제165조 제1항, 민사집행법 제56조",
        ),
        Pushback(
            "너무 오래돼서 시효가 끝났어요.",
            "그동안 상대방이 조금이라도 갚았거나 갚겠다고 약속했다면 그때부터 시효가 다시 시작됩니다. 그런 문자나 이체 기록을 찾아보세요.",
            "민법 제168조, 제178조",
        ),
    ]
    return cards


def drafts(facts: dict[str, str], today: date) -> list[Document]:
    return [loan_letter(facts, today)]


def loan_letter(facts: dict[str, str], today: date) -> Document:
    """내용증명: asks for money lent back by a set day, the first step of rule above."""
    amount = _won(_known(facts, "claim_amount"), "[받을 돈]원")
    lines = [
        "대여금 반환 청구서",
        "",
        "수신인: [상대방 이름] / 주소: [상대방 주소]",
        "발신인: [이름] / 주소: [주소] / 연락처: [전화번호]",
        "",
        f"1. 발신인은 [빌려준 날] 수신인에게 {amount}을 빌려주었고, 수신인은 이를 "
        f"{_day(_known(facts, 'due_date'), '[갚기로 한 날]')}까지 갚기로 하였습니다.",
        "2. 그러나 수신인은 지금까지 위 돈을 갚지 않았습니다.",
        f"3. 이 글을 받은 날부터 [기한, 예: 7]일 안에 {amount}을 아래 계좌로 갚아 주시기 바랍니다.",
        "   계좌: [은행 이름, 계좌번호, 예금주]",
        "4. 기한까지 갚지 않으면 지급명령 신청 등 법적 절차를 밟겠습니다.",
        "",
        _day(today.isoformat(), ""),
        "발신인 [이름]",
    ]
    return Document(
        "loan_letter",
        "대여금 반환 청구 내용증명",
        "빌려준 돈을 언제까지 갚으라고 요구했다는 기록을 남겨요. 나중에 지급명령이나 소송에서 증거가 돼요.",
        "\n".join(lines),
        [
            "우체국에서 3부를 내용증명 우편으로 보내요(인터넷우체국에서도 돼요). 1부는 보관해요.",
        ],
        ["차용증", "계좌 이체 내역", "갚겠다고 한 문자·메신저 대화"],
    )
