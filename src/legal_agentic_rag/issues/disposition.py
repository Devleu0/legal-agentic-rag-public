"""과태료·행정처분 다투기 (disposition): a fine (과태료: 60-day objection) or another
administrative disposition (30-day objection, 90-day appeal or suit, a stay). Taxes,
insurance, building fees and police tickets are kept out by case.NOT_DISPOSITION and
case.POLICE_TICKET.
"""

from datetime import date, timedelta

from legal_agentic_rag.documents import Document, _day, _known
from legal_agentic_rag.issues.common import Facts, Issue, Plan, Pushback, Step

ISSUE = Issue("disposition", "admin", "과태료·행정처분 다투기",
              # Not 고지서, 딱지 or 이의제기 alone: a tax or insurance bill, a police 범칙금 notice
              # and a building's fee have procedures of their own (case.NOT_DISPOSITION).
              ("과태료", "과징금", "영업정지", "허가취소", "허가 취소", "행정처분", "처분 통지", "행정심판",
               "주정차 위반", "주차위반", "주차 위반"),
              ("disposition_kind", "notice_date", "issuer"),
              ("질서위반행위규제법 제20조", "행정기본법 제36조", "행정심판법 제27조", "행정소송법 제20조"))

# How the model that names a message's issue reads this one (case.CLASSIFY_PROMPT).
CLASSIFY_HINT = "과태료·과징금·영업정지 같은 행정기관의 처분이나 고지서를 받았고 다투거나 대응하려 함"

# Asked next beside the answer (guide.FOLLOW_UPS): written by hand, naming no issue keyword.
FOLLOW_UPS = (
    "고지서에 대한 이의제기는 언제까지 어떻게 하나요?",
    "다투지 않고 기한 안에 내면 감경을 받을 수 있나요?",
    "이의제기를 하면 그다음은 어떻게 되나요?",
)


# Days from the notice within which each way of contesting it must start.
FINE_OBJECTION_DAYS = 60  # 질서위반행위규제법 제20조 제1항
OBJECTION_DAYS = 30  # 행정기본법 제36조 제1항
APPEAL_DAYS = 90  # 행정심판법 제27조 제1항, 행정소송법 제20조 제1항


def _within(notice: date | None, days: int, today: date) -> str:
    """"2026-12-30까지(통지 받은 날부터 60일)", moved past a weekend (민법 제161조, 행정기본법
    제6조 제1항), and marked when it has passed; "" when the day of notice is unknown.
    Passed by a few days only, a public holiday this code does not know may still keep
    it open, so it says so, as the dismissal deadline does (case.HOLIDAY_SLACK_DAYS)."""
    if notice is None:
        return ""
    from legal_agentic_rag.case import HOLIDAY_SLACK_DAYS, last_filing_day

    last = last_filing_day(notice + timedelta(days=days))
    over = (today - last).days
    passed = (
        ""
        if over <= 0
        else f" (오늘 {today.isoformat()} 기준 지났을 수 있음: 마지막 날이 공휴일이었다면 그다음 날까지, 민법 제161조)"
        if over <= HOLIDAY_SLACK_DAYS
        else f" (오늘 {today.isoformat()} 기준 지남)"
    )
    return f"{last.isoformat()}까지(통지 받은 날부터 {days}일){passed}"


def rule(f: Facts) -> Plan:
    plan = Plan(articles=["질서위반행위규제법 제20조", "행정기본법 제36조", "행정심판법 제27조", "행정소송법 제20조"])
    # Only "과태료" said outright: a 주정차 or 신호 위반 notice may be a police 범칙금, with another route.
    kind = f.get("disposition_kind") or ("과태료" if f.says("과태료") else None)
    notice = f.day("notice_date")
    fine = kind == "과태료"
    other = kind == "그 밖의 처분"
    if not other:
        plan.diagnosis.append(
            ("과태료" if fine else "과태료라면, 과태료")
            + " 부과에 불복할 때 통지를 받은 날부터 60일 안에 그 행정청에 서면으로 이의제기를 할 수 있습니다. "
            "이의제기를 하면 과태료 부과는 효력을 잃고, 행정청이 법원에 알려 재판으로 정합니다(질서위반행위규제법 제20조, 제21조)."
        )
        plan.diagnosis.append(
            "다툴 생각이 없다면, 의견 제출 기한 안에 스스로 내면 과태료를 감경받을 수 있는지 고지서에서 확인하세요(질서위반행위규제법 제18조)."
        )
        plan.steps.append(Step(
            ("" if fine else "과태료라면 ") + "고지서를 보낸 행정청에 이의제기서를 서면으로 내세요.",
            "질서위반행위규제법 제20조",
            deadline=_within(notice, FINE_OBJECTION_DAYS, f.today),
            agencies=("issuer",),
        ))
    if not fine:
        lead = "" if other else "과태료가 아닌 처분이라면 "
        plan.diagnosis.append(
            lead + "처분을 받은 날부터 30일 안에 그 행정청에 이의신청을 할 수 있습니다(행정기본법 제36조). "
            "행정심판은 처분이 있음을 안 날부터 90일 안에, 처분이 있었던 날부터 180일 안에 청구해야 하고(행정심판법 제27조), "
            "취소소송도 안 날부터 90일 안에 내야 합니다(행정소송법 제20조)."
        )
        plan.diagnosis.append(
            "행정심판을 청구해도 처분의 집행은 멈추지 않습니다. 영업정지처럼 바로 손해가 생기면 집행정지를 함께 신청하세요(행정심판법 제30조)."
        )
        committee = (
            "시·도지사 소속 행정심판위원회(시·도청)가 맡습니다(행정심판법 제6조 제3항)"
            if f.get("issuer") == "시·군·구청"
            else "어느 위원회에 내는지는 처분서의 행정심판 안내에 적혀 있습니다(행정심판법 제58조)"
        )
        plan.steps.append(Step(
            f"{lead}처분한 행정청에 이의신청을 하세요. 이의신청을 해도 행정심판·소송 기한은 따로 확인하세요.",
            "행정기본법 제36조",
            deadline=_within(notice, OBJECTION_DAYS, f.today),
            agencies=("issuer",),
        ))
        plan.steps.append(Step(
            f"{lead}행정심판을 청구하세요. 온라인행정심판에서 낼 수 있고, {committee}.",
            "행정심판법 제27조, 제23조",
            deadline=_within(notice, APPEAL_DAYS, f.today),
            agencies=("simpan",),
        ))
        plan.steps.append(Step(
            f"{lead}법원에 취소소송을 낼 수도 있습니다. 행정심판을 거쳤다면 재결서를 받은 날부터 90일 안에 냅니다.",
            "행정소송법 제20조",
            deadline=_within(notice, APPEAL_DAYS, f.today),
            agencies=("klac",),
        ))
    return plan


def pushbacks(f: Facts) -> list[Pushback]:
    kind = f.get("disposition_kind") or ("과태료" if f.says("과태료") else None)
    cards = []
    if kind != "그 밖의 처분":
        cards.append(Pushback(
            "이의제기해 봐야 과태료는 그대로예요.",
            "기한 안에 이의제기를 하면 과태료 부과는 효력을 잃고, 법원이 재판으로 낼지와 금액을 정합니다. "
            "다만 법원도 과태료를 정할 수 있으니, 다툴 사정(사실과 다름, 정당한 이유)을 자료로 준비하세요.",
            "질서위반행위규제법 제20조 제2항, 제21조, 제36조",
        ))
    if kind != "과태료":
        cards.append(Pushback(
            "행정심판을 냈으니 처분(영업정지)은 일단 멈추죠?",
            "행정심판이나 소송을 내도 처분의 집행은 저절로 멈추지 않습니다. 바로 손해가 생기면 집행정지를 함께 신청해야 해요.",
            "행정심판법 제30조, 행정소송법 제23조",
        ))
    return cards


def drafts(facts: dict[str, str], today: date) -> list[Document]:
    if _known(facts, "disposition_kind") != "그 밖의 처분":
        return [fine_objection(facts, today)]
    return []


def fine_objection(facts: dict[str, str], today: date) -> Document:
    """과태료 이의제기서: within 60 days of the notice, to the office that sent it
    (질서위반행위규제법 제20조 제1항)."""
    lines = [
        "과태료 부과 이의제기서",
        "",
        "받는 곳: [고지서를 보낸 행정청과 담당 부서]",
        "이의제기인: [이름] / 생년월일: [생년월일] / 주소: [주소] / 연락처: [전화번호]",
        f"과태료 부과 통지를 받은 날: {_day(_known(facts, 'notice_date'), '[통지 받은 날]')}",
        "고지서 번호(부과 번호): [고지서에 적힌 번호] / 위반 내용: [고지서에 적힌 위반 내용] / 금액: [과태료 금액]원",
        "",
        "이의제기 이유",
        "[위반하지 않았거나 과태료가 부당한 이유. 예: 그 시각에 차를 다른 곳에 두었음, 긴급한 사정이 있었음]",
        "",
        "위와 같이 질서위반행위규제법 제20조 제1항에 따라 과태료 부과에 이의를 제기합니다.",
        "",
        _day(today.isoformat(), ""),
        "이의제기인 [이름]",
    ]
    return Document(
        "fine_objection",
        "과태료 이의제기서",
        "과태료가 부당하다고 서면으로 다투는 서류예요. 내면 과태료 부과는 효력을 잃고 법원 재판으로 넘어가요.",
        "\n".join(lines),
        [
            "고지서를 보낸 행정청 담당 부서에 직접 내거나 등기우편으로 보내요. 접수증이나 등기 영수증을 보관해요.",
            "통지를 받은 날부터 60일 안에 도착해야 해요.",
        ],
        ["과태료 고지서", "위반하지 않았다는 자료(사진, 영수증, 일정 기록 등)"],
    )
