"""보증금 반환 (deposit_return): a home's deposit not returned, or at risk in a sale or an auction.

The drafts are a demand letter (before the lease ends, a notice that it ends) and, once it
has ended, the lease registration order application (주택임대차보호법 제3조의3).
"""

from datetime import date

from legal_agentic_rag.documents import Document, _day, _known, _won
from legal_agentic_rag.issues.common import Facts, Issue, Plan, Pushback, Step, _add_months, _amount, money_steps

ISSUE = Issue("deposit_return", "lease", "보증금 반환",
              ("보증금", "전세금", "돌려받", "안 돌려", "안돌려", "반환"),
              ("contract_end", "moved_out", "registered", "deposit"),
              ("주택임대차보호법 제3조의3", "주택임대차보호법 제3조", "주택임대차보호법 제3조의2", "주택임대차보호법 제4조"))

# How the model that names a message's issue reads this one (case.CLASSIFY_PROMPT).
CLASSIFY_HINT = "집주인이 전세·월세 보증금을 안 돌려주거나 일부만 주거나 깎으려 함, 살던 집의 경매·매매로 보증금이 걱정됨"

# Asked next beside the answer (guide.FOLLOW_UPS): written by hand, naming no issue keyword.
FOLLOW_UPS = (
    "임차권등기명령은 어디에 어떻게 신청하나요?",
    "임차권등기명령에 든 비용은 집주인에게 청구할 수 있나요?",
    "세입자로 사는 집이 경매로 넘어가면 어떻게 되나요?",
)


def rule(f: Facts) -> Plan:
    plan = Plan(articles=["주택임대차보호법 제3조의3", "주택임대차보호법 제3조의2", "주택임대차보호법 제14조"])
    end = f.day("contract_end")
    moved = f.get("moved_out")
    registered = f.get("registered")
    if end and end > f.today:
        notify_by = _add_months(end, -2)
        plan.articles.append("주택임대차보호법 제6조")
        plan.diagnosis.append(
            f"계약이 아직 끝나지 않았습니다(종료일 {end.isoformat()}). 계약이 끝나면 다음 세입자가 들어오는지와 "
            "관계없이 집주인은 보증금을 돌려줘야 합니다."
        )
        if notify_by > f.today:
            plan.steps.append(Step(
                "계약을 끝내려면 만료 2개월 전까지 집주인에게 계약을 끝내겠다는 뜻을 문자·내용증명처럼 기록이 남는 방법으로 "
                "알리세요. 알리지 않으면 같은 조건으로 계약이 갱신된 것으로 봅니다.",
                "주택임대차보호법 제6조",
                f"{notify_by.isoformat()} 전에(만료 2개월 전)",
            ))
        else:
            plan.diagnosis.append(
                f"만료 2개월 전({notify_by.isoformat()})이 지났습니다. 그 전에 집주인이나 세입자가 계약을 끝낸다고 알렸다면 계약은 "
                "예정대로 끝납니다. 아무도 알리지 않았다면 같은 조건으로 묵시적으로 갱신되었을 수 있고, 이때 세입자는 언제든 "
                "해지를 통지할 수 있으며 집주인이 받은 날부터 3개월 뒤 효력이 생깁니다(주택임대차보호법 제6조, 제6조의2)."
            )
    if registered == "네":
        plan.diagnosis.append("전입신고와 확정일자를 갖췄으니, 집이 경매·공매로 넘어가도 순위에 따라 보증금을 먼저 받을 수 있습니다(주택임대차보호법 제3조의2).")
    elif registered == "아니요":
        plan.steps.append(Step(
            "확정일자를 아직 받지 않았다면 지금이라도 받으세요(주민센터, 인터넷등기소). 받은 날부터 우선변제 순위가 생깁니다. "
            "전입신고(주민등록)는 보증금을 받을 때까지 옮기지 마세요.",
            "주택임대차보호법 제3조의2",
            agencies=("iros",),
        ))
    if f.says("팔았", "매매", "새 집주인", "주인이 바뀌", "집주인이 바뀌"):
        plan.articles.append("주택임대차보호법 제3조")
        plan.diagnosis.append(
            "전입신고를 하고 살고 있어 대항력이 있다면, 새 집주인이 임대인 지위를 이어받아 보증금을 돌려줄 의무를 집니다"
            "(주택임대차보호법 제3조 제4항)."
        )
    if f.says("청소비", "도배", "원상복구", "원상회복", "수리비", "빼고"):
        plan.articles += ["민법 제615조", "민법 제654조"]
        plan.diagnosis.append(
            "평범하게 살면서 생긴 마모나 낡음(통상의 손모)은 세입자가 원상회복할 책임이 없어, 그 비용을 보증금에서 마음대로 "
            "뺄 수 없습니다(민법 제615조·제654조와 대법원 판례). 세입자가 고의나 과실로 망가뜨린 부분만 부담합니다."
        )
    if f.says("경매", "공매"):
        plan.articles += ["주택임대차보호법 제8조", "민사집행법 제88조"]
        plan.steps.append(Step(
            "경매 법원이 정한 배당요구 종기까지 배당요구를 하세요. 하지 않으면 배당을 받지 못할 수 있습니다.",
            "민사집행법 제88조",
        ))
        plan.steps.append(Step(
            "보증금이 소액이면 다른 권리자보다 먼저 일정액을 받는 최우선변제 대상인지 확인하세요. 기준 금액은 지역과 담보권 설정일에 따라 다릅니다.",
            "주택임대차보호법 제8조",
        ))
    if f.says("보증보험", "보증공사", "HUG", "반환보증"):
        plan.steps.append(Step(
            "가입한 보증기관(주택도시보증공사 등)에 보증금 반환(보증 이행)을 청구하세요. 보증기관은 보통 임차권등기를 먼저 마치라고 요구합니다.",
            "보증 약관",
            agencies=("hug",),
        ))
    if moved == "네":
        plan.diagnosis.append(
            "임차권등기 없이 이사하거나 주민등록을 옮겼다면 대항력과 우선변제권을 잃었을 수 있습니다(주택임대차보호법 제3조, 제3조의2)."
        )
        plan.steps.append(Step(
            "지금이라도 집 소재지 관할 법원에 임차권등기명령을 신청하세요. 등기된 때부터 대항력과 우선변제권을 다시 갖춥니다(그 전 순위는 돌아오지 않습니다).",
            "주택임대차보호법 제3조의3",
            agencies=("ecfs",),
        ))
    else:
        plan.steps.append(Step(
            ("계약이 끝난 뒤에도 " if end and end > f.today else "")
            + "보증금을 다 돌려받기 전에 이사해야 한다면, 먼저 집 소재지 관할 법원에 임차권등기명령을 신청하고 등기부에 등기된 것을 "
            "확인한 뒤 이사하세요. 그래야 대항력과 우선변제권이 유지됩니다.",
            "주택임대차보호법 제3조의3",
            agencies=("ecfs",),
        ))
    plan.steps.append(Step("집주인에게 보증금을 돌려달라고 내용증명으로 요구하세요. 나중에 조정이나 소송에서 증거가 됩니다."))
    plan.steps.append(Step(
        "그래도 돌려주지 않으면 주택임대차분쟁조정위원회에 조정을 신청하거나, 아래처럼 법원 절차를 밟을 수 있습니다.",
        "주택임대차보호법 제14조",
        agencies=("klac",),
    ))
    plan.steps += money_steps(_amount(f, "deposit"))
    return plan


def pushbacks(f: Facts) -> list[Pushback]:
    cards = [
        Pushback(
            "새 세입자가 들어와야 보증금을 돌려줄 수 있어요.",
            "계약이 끝나면 집주인은 다음 세입자가 있든 없든 보증금을 돌려줘야 합니다. 새 세입자를 구하는 것은 집주인 사정이에요. "
            "보증금을 다 받을 때까지는 계약이 이어지는 것으로 보니, 돌려받기 전에 집을 비워 줄 의무도 없습니다.",
            "주택임대차보호법 제4조 제2항, 민법 제536조",
        ),
        Pushback(
            "청소비랑 도배비는 보증금에서 빼고 줄게요.",
            "평범하게 살면서 생긴 낡음(통상의 손모)은 세입자가 고쳐 놓을 책임이 없어 보증금에서 마음대로 뺄 수 없습니다. "
            "세입자가 잘못해서 망가뜨린 부분만 부담하고, 그것도 어디가 얼마인지 근거를 보여 달라고 하세요.",
            "민법 제615조, 제654조",
        ),
    ]
    if f.says("팔았", "매매", "새 집주인", "주인이 바뀌", "집주인이 바뀌", "팔렸"):
        cards.append(Pushback(
            "집을 팔았으니 보증금은 새 집주인한테 받으세요.",
            "전입신고를 하고 살고 있어 대항력이 있다면 새 집주인이 보증금을 돌려줄 의무를 이어받습니다. "
            "어느 쪽에 받을지 다툼이 생기면 매매 사실을 안 때 바로 상담하세요.",
            "주택임대차보호법 제3조 제4항",
        ))
    if f.says("묵시", "자동 연장", "자동으로 연장", "3개월 월세", "중도 해지", "중간에 나가"):
        cards.append(Pushback(
            "아무 말 없이 계약이 연장됐으니 나가려면 남은 기간 월세를 내세요.",
            "아무도 알리지 않아 같은 조건으로 연장(묵시적 갱신)됐다면 세입자는 언제든 계약 해지를 알릴 수 있고, "
            "집주인이 그 통지를 받은 날부터 3개월이 지나면 계약이 끝납니다. 남은 기간 월세를 다 낼 필요는 없어요.",
            "주택임대차보호법 제6조의2",
        ))
    return cards


def drafts(facts: dict[str, str], today: date) -> list[Document]:
    end = _known(facts, "contract_end")
    # A registration order is for a lease that has ended; before then, the notice letter.
    ended = end is None or date.fromisoformat(end) <= today
    return [deposit_letter(facts, today), *([lease_registration(facts)] if ended else [])]


def deposit_letter(facts: dict[str, str], today: date) -> Document:
    """내용증명: asks for the deposit back, or, before the end, gives notice that the
    lease ends then (so it is not renewed by silence, 주택임대차보호법 제6조)."""
    end = _known(facts, "contract_end")
    ended = end is not None and date.fromisoformat(end) <= today
    deposit = _won(_known(facts, "deposit"), "[보증금 금액]원")
    lines = [
        "임대차보증금 반환 청구서" if ended or end is None else "임대차계약 종료 통지서",
        "",
        "수신인(임대인): [임대인 이름]",
        "수신인 주소: [임대인 주소]",
        "발신인(임차인): [임차인 이름]",
        "발신인 주소: [임차 주택 주소]",
        "",
        "1. 발신인은 수신인과 [임차 주택 주소]에 관하여 보증금 "
        f"{deposit}, 임대차 기간 [계약 시작일]부터 {_day(end, '[계약 종료일]')}까지로 하는 주택임대차계약을 맺었습니다.",
    ]
    if ended or end is None:
        lines += [
            f"2. 위 임대차계약은 {_day(end, '[계약 종료일]')} 기간 만료로 종료되었습니다. 그러나 수신인은 아직 보증금을 돌려주지 않고 있습니다.",
            f"3. 수신인은 [반환 기한(예: 이 글을 받은 날부터 7일)]까지 보증금 {deposit}을 아래 계좌로 돌려주시기 바랍니다.",
            "   계좌: [은행 이름] [계좌번호] (예금주: [예금주])",
            "4. 위 기한까지 돌려주지 않으면 발신인은 임차권등기명령 신청(주택임대차보호법 제3조의3), 지급명령 신청 또는 "
            "보증금반환 소송 같은 법적 절차를 진행할 예정이며, 그에 따른 지연손해금과 비용도 청구할 수 있음을 알려 드립니다.",
        ]
    else:
        lines += [
            f"2. 발신인은 위 임대차계약을 갱신하지 않고 {_day(end, '[계약 종료일]')} 기간 만료로 종료하고자 이를 통지합니다"
            "(주택임대차보호법 제6조 제1항).",
            f"3. 수신인은 계약 종료일에 보증금 {deposit}을 아래 계좌로 돌려주시기 바랍니다. 다음 임차인이 들어오는지와 관계없이 "
            "계약이 끝나면 보증금을 돌려주어야 합니다.",
            "   계좌: [은행 이름] [계좌번호] (예금주: [예금주])",
        ]
    lines += ["", _day(today.isoformat(), ""), "발신인 [임차인 이름] (서명)"]
    return Document(
        "deposit_letter",
        "내용증명: " + ("보증금 반환 청구" if ended or end is None else "계약 종료 통지"),
        "집주인에게 보낸 요구를 날짜와 내용까지 증명해 두는 우편이에요. 나중에 조정이나 소송에서 증거가 돼요.",
        "\n".join(lines),
        [
            "빈칸을 모두 채우고 같은 내용으로 3부를 인쇄해 서명해요.",
            "우체국 창구에서 '내용증명'으로 보내요(인터넷우체국에서도 보낼 수 있어요). 1부는 상대방, 1부는 우체국, 1부는 내가 보관해요.",
        ],
        ["임대차계약서 사본(보관용)", "보증금을 낸 기록(계좌이체 내역 등)"],
    )


def lease_registration(facts: dict[str, str]) -> Document:
    """임차권등기명령 신청서: what the court form asks, filled with the facts, so the
    person can move out without losing priority (주택임대차보호법 제3조의3)."""
    end = _known(facts, "contract_end")
    deposit = _won(_known(facts, "deposit"), "[보증금 금액]원")
    lines = [
        "주택임차권등기명령 신청서",
        "",
        "신청인(임차인): [이름] / 주소: [주소] / 연락처: [전화번호]",
        "피신청인(임대인): [임대인 이름] / 주소: [임대인 주소]",
        "",
        "신청 취지",
        "별지 목록 기재 건물에 관하여 아래와 같은 주택임차권등기를 명한다라는 결정을 구합니다.",
        "  1. 임대차계약일자: [계약한 날짜]",
        f"  2. 임차보증금: {deposit} / 차임: [월세가 있으면 금액, 없으면 없음]",
        "  3. 주민등록(전입신고)일자: [전입신고한 날짜]",
        "  4. 점유 시작일자: [이사 들어온 날짜]",
        "  5. 확정일자: [확정일자 받은 날짜]",
        "  6. 임차 범위: [집 전체 또는 빌린 부분]",
        "",
        "신청 이유",
        f"1. 신청인은 피신청인과 위 건물에 관하여 보증금 {deposit}의 임대차계약을 맺고 살고 있습니다.",
        f"2. 위 임대차계약은 {_day(end, '[계약 종료일]')} 기간 만료로 종료되었으나, 피신청인은 아직 보증금을 돌려주지 않고 있습니다.",
        "3. 이에 주택임대차보호법 제3조의3에 따라 임차권등기명령을 신청합니다.",
        "",
        "[신청일]",
        "신청인 [이름] (서명 또는 날인)",
        "[관할 지방법원 이름] 귀중",
    ]
    return Document(
        "lease_registration",
        "임차권등기명령 신청서",
        "보증금을 다 받기 전에 이사해도 먼저 돌려받을 권리를 지키는 등기를 법원에 신청하는 서류예요. 등기가 된 것을 확인한 뒤 이사해야 해요.",
        "\n".join(lines),
        [
            "집 주소를 관할하는 지방법원(지원·시군법원)에 내거나, 대법원 전자소송(ecfs.scourt.go.kr)으로 온라인 신청해요.",
            "인지대, 송달료, 등록면허세 같은 비용이 들어요. 금액은 법원 안내를 확인하고, 이 비용은 나중에 집주인에게 청구할 수 있어요(주택임대차보호법 제3조의3).",
            "결정이 나고 등기부에 임차권등기가 올라간 것을 확인한 뒤 이사하고 전입신고를 옮겨요.",
        ],
        [
            "건물 등기사항증명서",
            "주민등록등본(전입신고 확인)",
            "확정일자가 찍힌 임대차계약서 사본",
            "계약이 끝났음을 보여 주는 자료(내용증명 등)",
            "부동산 목록(별지)",
        ],
    )
