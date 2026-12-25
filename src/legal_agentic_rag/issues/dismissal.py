"""해고 (dismissal): told not to come back. Notice pay (근로기준법 제26조) applies in any
workplace; the dismissal rules and the remedy application (제23조, 제27조, 제28조) only in
workplaces of five or more. The remedy deadline itself is case.remedy_deadline, which
case.derived_lines also gives the answer model.
"""

from datetime import date

from legal_agentic_rag.calculators import notice_pay
from legal_agentic_rag.documents import Document, _day, _known, _won
from legal_agentic_rag.issues.common import LABOR_OFFICE, Facts, Issue, Plan, Pushback, Step

ISSUE = Issue("dismissal", "labor", "해고",
              ("해고", "잘렸", "잘린", "나오지 말", "그만 나와", "그만두라", "권고사직"),
              ("workplace_size", "start_date", "dismissal_date", "written_notice", "monthly_wage"),
              ("근로기준법 제23조", "근로기준법 제26조", "근로기준법 제27조", "근로기준법 제28조"))

# How the model that names a message's issue reads this one (case.CLASSIFY_PROMPT).
CLASSIFY_HINT = "회사·가게에서 그만 나오라는 말을 들음, 해고·권고사직 통보"

# Asked next beside the answer (guide.FOLLOW_UPS): written by hand, naming no issue keyword.
FOLLOW_UPS = (
    "노동위원회 구제신청은 언제까지 해야 하나요?",
    "회사가 30일 전에 알려 주지 않았으면 수당을 받을 수 있나요?",
    "구제신청에서 이기면 일하지 못한 기간의 임금도 받을 수 있나요?",
)


def rule(f: Facts) -> Plan:
    plan = Plan(articles=["근로기준법 제23조", "근로기준법 제26조", "근로기준법 제27조", "근로기준법 제28조"])
    size = f.get("workplace_size")
    dismissed = f.day("dismissal_date")
    months = f.months_worked("start_date", "dismissal_date")
    from legal_agentic_rag.case import remedy_deadline, shown_deadline

    deadline, last_day, state = remedy_deadline(dismissed, f.today) if dismissed else (None, None, "open")

    if size == "4명 이하":
        plan.diagnosis.append(
            "상시 4명 이하 사업장에는 부당해고 제한(근로기준법 제23조 제1항), 서면 통지(제27조), "
            "노동위원회 구제신청(제28조) 규정이 적용되지 않습니다(근로기준법 시행령 별표 1). "
            "해고 예고(제26조)는 4명 이하 사업장에도 적용됩니다."
        )
    else:
        condition = "" if size == "5명 이상" else "상시 근로자가 5명 이상이라면 "
        if size != "5명 이상":
            plan.diagnosis.append(
                "상시 근로자가 5명 이상이면 부당해고 구제신청을 할 수 있고, 4명 이하이면 할 수 없습니다"
                "(근로기준법 제11조, 시행령 별표 1). 먼저 근로자 수를 확인하세요."
            )
        else:
            plan.diagnosis.append("상시 5명 이상 사업장이라 정당한 이유 없는 해고는 부당해고입니다(근로기준법 제23조 제1항).")
        if f.says("수습", "시용"):
            plan.diagnosis.append(
                "수습 기간이라도 해고에는 정당한 이유가 필요합니다(근로기준법 제23조 제1항). "
                "다만 정식 채용 후보다는 넓게 인정될 수 있습니다."
            )
        if f.says("경영", "구조조정", "정리해고", "인원 감축", "감원"):
            plan.articles.append("근로기준법 제24조")
            plan.diagnosis.append(
                "경영상 이유에 의한 해고는 긴박한 경영상 필요, 해고를 피하려는 노력, 합리적이고 공정한 "
                "대상자 선정, 해고 50일 전까지 근로자 대표에게 알리고 성실히 협의하는 것을 모두 갖춰야 "
                "합니다(근로기준법 제24조)."
            )
        notice = f.get("written_notice")
        if notice == "아니요":
            plan.diagnosis.append(
                f"{condition}해고 사유와 시기를 서면으로 받지 않은 해고는 효력이 없습니다(근로기준법 제27조). "
                "이 규정은 근속 기간과 관계없이 적용됩니다."
                + (" 문자나 카카오톡 통보가 서면으로 인정되는지는 사안에 따라 다릅니다." if f.says("문자", "카톡", "카카오") else "")
            )
        elif notice == "네":
            plan.diagnosis.append("해고 통지서를 받았으니 서면 통지(근로기준법 제27조)는 갖춘 것으로 보입니다. 해고에 정당한 이유가 있는지가 쟁점입니다.")
        else:
            plan.diagnosis.append(f"{condition}해고 사유와 시기를 서면으로 알리지 않은 해고는 효력이 없습니다(근로기준법 제27조). 근속 기간과는 관계없습니다.")
        if state == "passed":
            plan.diagnosis.append(
                f"노동위원회 구제신청 기한(해고일부터 3개월, {deadline.isoformat()})이 이미 지났습니다(근로기준법 제28조 제2항)."
            )
            plan.steps.append(Step(
                "대신 법원에 해고무효확인 소송(민사소송)을 낼 수 있습니다. 소송 전에 대한법률구조공단이나 노동 상담 기관에 상담하세요.",
                "민사소송",
                agencies=("klac", "ecfs"),
            ))
        elif state == "maybe":
            plan.diagnosis.append(
                f"노동위원회 구제신청 기한(해고일부터 3개월, {deadline.isoformat()})이 지났을 수 있습니다(근로기준법 제28조 제2항). "
                "다만 마지막 날이 토요일이나 공휴일이면 그다음 날까지 낼 수 있어요(민법 제161조)."
            )
            plan.steps.append(Step(
                f"{condition}마지막 날에 공휴일이 겹쳤는지 오늘 바로 지방노동위원회에 확인하고, 아직 기한 안이면 부당해고 구제신청을 하세요.",
                "근로기준법 제28조, 민법 제161조",
                "공휴일이 겹쳤다면 아직 낼 수 있어요",
                agencies=("nlrc",),
            ))
            plan.steps.append(Step(
                "기한이 지났다면 법원에 해고무효확인 소송(민사소송)을 낼 수 있습니다. 대한법률구조공단이나 노동 상담 기관에 상담하세요.",
                "민사소송",
                agencies=("klac", "ecfs"),
            ))
        else:
            plan.steps.append(Step(
                f"{condition}사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요.",
                "근로기준법 제28조",
                shown_deadline(deadline, last_day, f.today) if deadline else "해고일부터 3개월 안",
                agencies=("nlrc",),
            ))

    if months is not None and months < 3:
        plan.diagnosis.append("계속 근로 기간이 3개월 미만이라 해고 예고 규정이 적용되지 않습니다(근로기준법 제26조 제1호).")
    else:
        condition = "" if months is not None else "계속 근로가 3개월 이상이고, "
        amount = notice_pay(f.wage()) if f.wage() else None
        plan.steps.append(Step(
            f"{condition}30일 전에 해고를 예고받지 못했다면 30일분 이상의 통상임금(해고예고수당)을 회사에 청구하세요. "
            + (f"월급 {f.wage():,}원이면 약 {amount.amount:,}원입니다. " if amount else "")
            + f"주지 않으면 {LABOR_OFFICE}에 진정할 수 있습니다.",
            "근로기준법 제26조",
            agencies=("moel",),
            calculator={"kind": "notice_pay"},
            amount=amount.to_dict() if amount else None,
        ))
    return plan


def pushbacks(f: Facts) -> list[Pushback]:
    size = f.get("workplace_size")
    small = size == "4명 이하"
    months = f.months_worked("start_date", "dismissal_date")
    cards = []
    if small:
        cards.append(Pushback(
            "5인 미만 사업장이라 마음대로 해고할 수 있어요.",
            "4명 이하 사업장이면 부당해고 구제신청은 할 수 없는 게 맞습니다. 하지만 3개월 넘게 일했다면 30일 전에 해고를 "
            "예고하거나, 그러지 않으면 30일분 이상의 통상임금(해고예고수당)을 줘야 하는 것은 4명 이하 사업장에도 똑같이 적용돼요.",
            "근로기준법 제26조, 시행령 별표 1",
        ))
    else:
        cards.append(Pushback(
            "우리는 5인 미만 사업장이라 해고에 제한이 없어요.",
            "근로자 수는 사장이 말하는 숫자가 아니라 최근 1개월 동안 일한 사람 수의 평균(상시 근로자 수)으로 셉니다. "
            "아르바이트, 단시간 근로자도 들어가요. 근무표나 급여 명세로 직접 세어 보세요. 5명 이상이면 정당한 이유 없는 해고는 무효입니다.",
            "근로기준법 제11조, 시행령 제7조의2",
        ))
    if f.says("수습", "시용") or (months is not None and months < 3):
        cards.append(Pushback(
            "수습 기간이니 그냥 내보내도 돼요.",
            "수습 기간에도 해고하려면 정당한 이유가 있어야 합니다(정식 채용 뒤보다 넓게 인정될 수는 있어요). "
            + ("다만 4명 이하 사업장이면 이 제한이 적용되지 않습니다. " if small else "")
            + "일한 기간이 3개월 미만이면 해고 예고 규정은 적용되지 않아요.",
            "근로기준법 제23조 제1항, 제26조 제1호",
        ))
    if not small:
        cards.append(Pushback(
            "말로 했으니 해고 통보는 끝난 거예요.",
            ("5명 이상 사업장이라면 " if size is None else "")
            + "해고 사유와 시기를 서면으로 알리지 않은 해고는 효력이 없습니다. 말로만 들었다면 서면 통지서를 달라고 하세요.",
            "근로기준법 제27조",
        ))
    cards.append(Pushback(
        "해고 말고 자진 퇴사로 처리하게 사직서 써 주세요.",
        "사직서를 쓰면 스스로 그만둔 것으로 볼 수 있어 부당해고를 다투기 어렵고, 실업급여도 받지 못할 수 있습니다. "
        "그 자리에서 바로 쓰지 말고, 회사가 해고하는 것이라는 문자나 녹음을 남긴 뒤 상담하세요.",
        "고용보험법 제58조",
    ))
    return cards


def drafts(facts: dict[str, str], today: date) -> list[Document]:
    dismissed = _known(facts, "dismissal_date")
    from legal_agentic_rag.case import remedy_deadline

    # Still drafted while a public holiday may have kept the deadline open.
    open_ = dismissed is None or remedy_deadline(date.fromisoformat(dismissed), today)[2] != "passed"
    if _known(facts, "workplace_size") != "4명 이하" and open_:
        return [remedy_application(facts, today)]
    return []


def remedy_application(facts: dict[str, str], today: date) -> Document:
    """부당해고 구제신청서: what the labor commission's form asks, filled with the facts
    (근로기준법 제28조). Only offered where it can still be filed."""
    from legal_agentic_rag.case import remedy_deadline

    dismissed = _known(facts, "dismissal_date")
    deadline = None
    if dismissed:
        plain, last, _ = remedy_deadline(date.fromisoformat(dismissed), today)
        # Past three months that ended on a weekend, the next weekday (민법 제161조).
        deadline = (last if plain < today else plain).isoformat()
    notice = _known(facts, "written_notice")
    reasons = [
        f"1. 신청인은 {_day(_known(facts, 'start_date'), '[입사일]')}부터 피신청인 사업장에서 [하던 일]을 하며 "
        f"월 {_won(_known(facts, 'monthly_wage'), '[월급]원')}을 받고 일했습니다.",
        f"2. 피신청인은 {_day(dismissed, '[해고 통보일]')} 신청인에게 해고를 통보했습니다. 해고 사유는 [회사가 말한 사유, 없으면 '듣지 못함']입니다.",
    ]
    if notice == "아니요":
        reasons.append("3. 피신청인은 해고 사유와 시기를 서면으로 알리지 않았습니다(근로기준법 제27조).")
    else:
        reasons.append("3. [해고 통보를 받은 방식과 내용]")
    reasons.append("4. 위 해고는 정당한 이유가 없는 해고입니다(근로기준법 제23조 제1항). [해고 사유가 사실과 다르거나 지나친 이유]")
    lines = [
        "부당해고 구제신청서",
        "",
        "신청인(근로자): [이름] / 생년월일: [생년월일] / 주소: [주소] / 연락처: [전화번호]",
        "피신청인(사용자): 사업장 이름: [상호] / 대표자: [대표자 이름] / 사업장 주소: [사업장 주소] / "
        f"상시 근로자 수: {_known(facts, 'workplace_size') or '[근로자 수]'}",
        "",
        "신청 취지",
        f"1. 피신청인이 신청인에게 한 {_day(dismissed, '[해고 통보일]')} 해고는 부당해고임을 인정한다.",
        "2. 피신청인은 신청인을 원직에 복직시키고, 해고 기간 동안 일했다면 받을 수 있었던 임금 상당액을 지급하라.",
        "   [복직을 원하지 않으면 2를 '피신청인은 원직 복직 대신 금전보상을 하라(근로기준법 제30조 제3항)'로 바꿉니다]",
        "",
        "신청 이유",
        *reasons,
        "",
        "[신청일]",
        "신청인 [이름] (서명 또는 날인)",
        "[관할 지방노동위원회 이름] 귀중",
    ]
    return Document(
        "remedy_application",
        "부당해고 구제신청서",
        "해고가 부당하다고 노동위원회에 판단을 구하는 서류예요. 복직이나 해고 기간 임금을 받을 수 있어요.",
        "\n".join(lines),
        [
            "사업장 주소를 관할하는 지방노동위원회에 내요. 노동위원회 누리집(nlrc.go.kr)에서 온라인으로도 낼 수 있어요. 비용은 들지 않아요.",
            f"해고일부터 3개월 안({_day(deadline, '[해고일부터 3개월]')}까지)에 내야 해요. 이 기간이 지나면 낼 수 없어요(근로기준법 제28조).",
        ],
        ["근로계약서", "해고 통보 증거(문자·카톡 캡처, 녹음 등)", "급여명세서나 월급이 들어온 통장 내역", "일한 기간을 보여 주는 자료(출퇴근 기록 등)"],
    )
