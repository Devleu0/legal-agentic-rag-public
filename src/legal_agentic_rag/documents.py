"""Document drafts: for the deposit a demand letter and a lease registration order
application, for wages a petition, for a dismissal a remedy application, for money
lent a demand letter, for a fine an objection, and for a crime a complaint (고소장,
made only from the "문서 만들기" form in forms.py).

The agent does not write these for the person (plan v3: forms stay user-filled). A
fixed template is filled in code with the facts the person confirmed, and everything
else is left as a marked blank ("[임대인 이름]") for them to fill, check and send
themselves. No model writes a word of it, so a date or amount in a draft is always
one the person gave or one computed in code.

A draft for one issue is in that issue's module (issues/), with drafts() choosing which
apply; this module holds what they share, the wage petition two labor issues use and
the complaint, which belongs to no issue.

The wording is a draft for the domain members (B: 내용증명·임차권등기명령, C: 진정서·
구제신청서) to check against the official forms before the final presentation.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

UNKNOWN = "모르겠어요"
BLANK = re.compile(r"\[[^\]\n]+\]")


@dataclass
class Document:
    id: str
    title: str
    purpose: str  # one line: what it is for
    body: str
    how_to_send: list[str] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)

    @property
    def blanks(self) -> list[str]:
        """The fields left for the person, each once: "[임대인 이름]"."""
        return list(dict.fromkeys(BLANK.findall(self.body)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "purpose": self.purpose,
            "body": self.body,
            "blanks": self.blanks,
            "how_to_send": list(self.how_to_send),
            "attachments": list(self.attachments),
        }


def _known(facts: dict[str, str], fact_id: str) -> str | None:
    value = facts.get(fact_id)
    return None if value in (None, "", UNKNOWN) else value


def _won(value: str | None, blank: str) -> str:
    return f"{int(value):,}원" if value and value.isdigit() else blank


def _day(value: str | None, blank: str) -> str:
    if not value:
        return blank
    day = date.fromisoformat(value)
    return f"{day.year}년 {day.month}월 {day.day}일"


def wage_petition(facts: dict[str, str], issue: str, today: date) -> Document:
    """임금체불 진정서: what the labor office's online form asks, filled with the facts,
    for unpaid wages or unpaid severance pay."""
    severance = issue == "severance"
    employed = _known(facts, "still_employed")
    end = _known(facts, "end_date")
    period_end = "재직 중" if employed == "네" else _day(end, "[퇴사일]")
    amount = _won(_known(facts, "unpaid_amount"), "[못 받은 금액]원") if not severance else "[못 받은 퇴직금]원"
    size = _known(facts, "workplace_size") or "[근로자 수]"
    if severance:
        claim = (
            f"진정인은 위 사업장에서 {_day(_known(facts, 'start_date'), '[입사일]')}부터 {period_end}까지 일하고 퇴직하였으나, "
            f"퇴직 후 14일이 지나도록 퇴직금 {amount}을 받지 못했습니다(근로자퇴직급여 보장법 제9조)."
        )
    elif employed == "네":
        claim = (
            f"진정인은 위 사업장에서 [하던 일]을 하며 매월 [월급]원을 받기로 하였으나, [못 받은 기간]의 임금 {amount}을 "
            "정해진 지급일에 받지 못했습니다(근로기준법 제43조)."
        )
    else:
        claim = (
            f"진정인은 위 사업장에서 [하던 일]을 하며 매월 [월급]원을 받기로 하였으나, 퇴직 후 14일이 지나도록 "
            f"[못 받은 기간]의 임금 {amount}을 받지 못했습니다(근로기준법 제36조)."
        )
    lines = [
        "퇴직금 체불 진정서" if severance else "임금체불 진정서",
        "",
        "진정인: [이름] / 연락처: [전화번호] / 주소: [주소]",
        "피진정인(사업주): [대표자 이름] / 사업장 이름: [상호] / 사업장 주소: [사업장 주소] / 근로자 수: " + size,
        f"근로 기간: {_day(_known(facts, 'start_date'), '[입사일]')} ~ {period_end}",
        f"못 받은 금액: {amount} (내역: [월별 또는 항목별 내역])",
        "",
        "진정 내용",
        claim,
        "체불된 금품을 받을 수 있도록 조사하여 조치해 주시기 바랍니다.",
        "",
        _day(today.isoformat(), ""),
        "진정인 [이름]",
    ]
    return Document(
        "wage_petition",
        "퇴직금 체불 진정서" if severance else "임금체불 진정서",
        "고용노동부에 체불을 알리고 조사를 요청하는 서류예요. 근로감독관이 사업주를 불러 사실을 확인해요.",
        "\n".join(lines),
        [
            "고용노동부 민원마당(minwon.moel.go.kr)의 임금체불 진정 화면에 이 내용을 옮겨 적어 내요.",
            "직접 내려면 사업장 주소를 관할하는 지방고용노동관서 민원실에 가져가요.",
        ],
        ["근로계약서", "급여명세서나 월급이 들어온 통장 내역", "출퇴근 기록, 업무 지시 문자 같은 일한 증거"],
    )


def criminal_complaint(facts: dict[str, str], today: date) -> Document:
    """고소장: the form the police take a complaint in, filled with what the person
    entered (roadmap R8). The agent does not judge whether it is a crime or will be
    punished; the person names the charge and tells what happened in their own words,
    and that text goes in as written."""
    kind = _known(facts, "crime_kind")
    charge = f"{kind} 혐의" if kind and kind != "그 밖의 범죄" else "[죄명, 예: 사기] 혐의"
    when = _day(_known(facts, "incident_date"), "[일어난 날짜]")
    where = _known(facts, "incident_place") or "[일어난 장소]"
    story = _known(facts, "story") or "[누가, 무엇을, 어떻게 했는지 있는 그대로. 들은 말이나 받은 돈처럼 확인할 수 있는 사실 위주로]"
    damage = _known(facts, "damage_amount")
    lines = [
        "고소장",
        "",
        "고소인: [이름] / 주민등록번호: [제출할 때 직접 적기] / 주소: [주소] / 연락처: [전화번호]",
        "피고소인: [이름, 모르면 '성명불상'] / 주소·연락처: [아는 만큼, 모르면 '모름'] / 고소인과의 관계: [예: 거래 상대방, 모르는 사람]",
        "",
        "고소 취지",
        f"고소인은 피고소인을 {charge}로 고소하오니, 철저히 수사하여 처벌하여 주시기 바랍니다.",
        "",
        "범죄 사실",
        f"피고소인은 {when} {where}에서 다음과 같은 일을 하였습니다.",
        story,
    ]
    if damage and damage.isdigit():
        lines.append(f"이로 인해 고소인은 {int(damage):,}원의 피해를 입었습니다.")
    lines += [
        "",
        "고소 이유",
        "[고소하게 된 경위. 예: 돌려 달라고 몇 차례 요구했으나 연락을 끊음]",
        "",
        "증거 자료",
        "1. [예: 계좌 이체 내역]",
        "2. [예: 문자·메신저 대화 캡처]",
        "3. [예: 진단서, 사진, 목격자 이름과 연락처]",
        "",
        "관련 사건",
        "같은 내용으로 다른 경찰서·검찰청에 고소하거나 법원에 소송을 낸 적이 있는지: [있음 또는 없음]",
        "",
        _day(today.isoformat(), ""),
        "고소인 [이름] (서명 또는 날인)",
        "[제출할 경찰서 이름] 귀중",
    ]
    return Document(
        "criminal_complaint",
        "고소장",
        "범죄 피해를 수사기관에 알리고 처벌을 구하는 서류예요. 처벌될지는 수사와 재판에서 정해지며, 이 서비스는 판단하지 않아요.",
        "\n".join(lines),
        [
            "가까운 경찰서 민원실(수사 민원 상담)에 신분증과 함께 내요. 범죄가 일어난 곳이나 피고소인 주소지 경찰서가 아니어도 받아요.",
            "인터넷 거래 사기 같은 사이버 범죄는 경찰청 사이버범죄 신고시스템(ecrm.police.go.kr)으로도 신고할 수 있어요.",
            "모욕죄처럼 고소가 있어야 처벌할 수 있는 범죄(친고죄)는 범인을 알게 된 날부터 6개월이 지나면 고소할 수 없어요(형사소송법 제230조 제1항).",
            "사실과 다른 내용으로 고소하면 무고죄로 처벌받을 수 있어요(형법 제156조). 아는 사실만 있는 그대로 적어요.",
        ],
        ["신분증", "증거 자료 사본(원본은 보관)", "피해 금액을 보여 주는 자료(이체 내역, 영수증 등)"],
    )


def make_documents(issue: str, facts: dict[str, str], today: str | None = None) -> list[Document]:
    """The drafts shown with a case's answer: its issue module's drafts; none for another issue."""
    # Imported here: the issue modules import Document and the helpers above from this module.
    from legal_agentic_rag.issues import BY_ID

    now = date.fromisoformat(today) if today else date.today()
    module = BY_ID.get(issue)
    return module.drafts(facts, now) if module else []
