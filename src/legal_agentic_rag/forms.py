"""The "문서 만들기" screen: every document draft (the issue modules' and documents.py's),
picked from a list and filled from a short form instead of from a conversation.

Each form asks only for the facts the template fills in; names, addresses and
account numbers stay as [빈칸] for the person to fill on their own screen, so they
are never sent here. Like the drafts shown with an answer, no model writes a word:
the text the person types goes into the template as written."""

from dataclasses import dataclass
from datetime import date
import re
from typing import Any

from legal_agentic_rag.case import FACTS
from legal_agentic_rag.documents import Document, criminal_complaint, wage_petition
from legal_agentic_rag.issues.deposit_return import deposit_letter, lease_registration
from legal_agentic_rag.issues.dismissal import remedy_application
from legal_agentic_rag.issues.disposition import fine_objection
from legal_agentic_rag.issues.money_claim import loan_letter

MAX_TEXT = 2000
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    kind: str  # "date" | "yes_no" | "number" | "choice" | "text" | "long_text"
    hint: str = ""
    options: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "kind": self.kind, "hint": self.hint, "options": list(self.options)}


def _fact(fact_id: str) -> Field:
    fact = FACTS[fact_id]
    options = ("네", "아니요") if fact.kind == "yes_no" else tuple(o for o in fact.options if o != "모르겠어요")
    return Field(fact.id, fact.label, fact.kind, fact.question, options)


COMPLAINT_FIELDS = (
    Field("crime_kind", "어떤 피해인가요", "choice", "정확히 모르면 '그 밖의 범죄'를 고르고 초안에서 고쳐 쓰세요.",
          ("사기", "폭행", "상해", "모욕", "명예훼손", "절도", "그 밖의 범죄")),
    Field("incident_date", "일어난 날짜", "date"),
    Field("incident_place", "일어난 장소", "text", "예: 광주광역시 북구 ○○동 ○○카페, 중고거래 앱"),
    Field("damage_amount", "피해 금액(원)", "number", "돈 피해가 없으면 비워 두세요."),
    Field("story", "있었던 일", "long_text",
          "누가, 무엇을, 어떻게 했는지 있는 그대로 적어 주세요. 이름·연락처는 초안에서 직접 채우세요."),
)


@dataclass(frozen=True)
class Template:
    id: str
    title: str
    summary: str
    group: str
    fields: tuple[Field, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "group": self.group,
            "fields": [field.to_dict() for field in self.fields],
        }


TEMPLATES = (
    Template("deposit_letter", "보증금 반환 내용증명", "집주인에게 보증금을 돌려 달라고(또는 계약을 끝낸다고) 알리는 우편", "전월세",
             (_fact("contract_end"), _fact("deposit"))),
    Template("lease_registration", "임차권등기명령 신청서", "보증금을 받기 전에 이사해도 권리를 지키는 등기 신청", "전월세",
             (_fact("contract_end"), _fact("deposit"))),
    Template("remedy_application", "부당해고 구제신청서", "해고가 부당하다고 노동위원회에 판단을 구하는 서류", "일·임금",
             (_fact("workplace_size"), _fact("start_date"), _fact("dismissal_date"), _fact("written_notice"), _fact("monthly_wage"))),
    Template("wage_petition", "임금체불 진정서", "못 받은 월급을 고용노동부에 알리고 조사를 요청", "일·임금",
             (_fact("still_employed"), _fact("unpaid_amount"), _fact("start_date"), _fact("end_date"), _fact("workplace_size"))),
    Template("severance_petition", "퇴직금 체불 진정서", "못 받은 퇴직금을 고용노동부에 알리고 조사를 요청", "일·임금",
             (_fact("start_date"), _fact("end_date"), _fact("workplace_size"))),
    Template("loan_letter", "대여금 반환 내용증명", "빌려준 돈을 언제까지 갚으라고 요구한 기록", "돈·생활",
             (_fact("claim_amount"), _fact("due_date"))),
    Template("fine_objection", "과태료 이의제기서", "과태료가 부당하다고 서면으로 다투는 서류", "돈·생활",
             (_fact("notice_date"),)),
    Template("criminal_complaint", "고소장", "범죄 피해를 경찰에 알리고 처벌을 구하는 서류", "범죄 피해",
             COMPLAINT_FIELDS),
)
TEMPLATES_BY_ID = {template.id: template for template in TEMPLATES}


def clean(template: Template, values: dict[str, str]) -> dict[str, str]:
    """The values the form may fill, checked; an empty one is dropped and left blank.
    ValueError names the first field that is not of its kind."""
    fields = {field.id: field for field in template.fields}
    facts: dict[str, str] = {}
    for key, raw in values.items():
        field = fields.get(key)
        value = (raw or "").strip()
        if field is None or not value:
            continue
        if field.kind == "date":
            if not DATE.fullmatch(value):
                raise ValueError(f"{field.label}: YYYY-MM-DD")
            date.fromisoformat(value)
        elif field.kind == "number":
            value = value.replace(",", "")
            if not value.isdigit():
                raise ValueError(f"{field.label}: 숫자만")
        elif field.kind in ("choice", "yes_no"):
            if value not in field.options:
                raise ValueError(f"{field.label}: {' / '.join(field.options)}")
        elif len(value) > MAX_TEXT:
            raise ValueError(f"{field.label}: {MAX_TEXT}자 이하")
        facts[key] = value
    return facts


def draft(template_id: str, values: dict[str, str], today: str | None = None) -> Document:
    """The draft for one template; KeyError for an unknown one."""
    template = TEMPLATES_BY_ID[template_id]
    facts = clean(template, values)
    now = date.fromisoformat(today) if today else date.today()
    if template_id == "deposit_letter":
        return deposit_letter(facts, now)
    if template_id == "lease_registration":
        return lease_registration(facts)
    if template_id == "remedy_application":
        return remedy_application(facts, now)
    if template_id == "wage_petition":
        return wage_petition(facts, "unpaid_wages", now)
    if template_id == "severance_petition":
        return wage_petition(facts, "severance", now)
    if template_id == "loan_letter":
        return loan_letter(facts, now)
    if template_id == "fine_objection":
        return fine_objection(facts, now)
    return criminal_complaint(facts, now)
