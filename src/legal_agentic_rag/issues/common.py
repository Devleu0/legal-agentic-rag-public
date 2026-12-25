"""What every issue module builds with: the issue's definition, the facts as the rules read
them, a plan's diagnosis and steps, the court steps every money claim shares, and the
"상대가 이렇게 말하면" card.

They live here rather than in case.py, plan.py and pushback.py, which list every issue
(case.ISSUES, plan.RULES, pushback.PUSHBACKS): an issue module importing those would import
itself. Those modules re-export these names, so plan.Plan and the rest still work. For the
same reason an issue module imports case.py's date helpers inside its functions.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from legal_agentic_rag.agencies import agencies

UNKNOWN = "모르겠어요"
RULE_PREFIX = "판단(규칙): "


@dataclass(frozen=True)
class Issue:
    id: str
    domain: str
    label: str
    keywords: tuple[str, ...]
    facts: tuple[str, ...]  # fact ids, most decisive first
    # The articles the issue is decided by, searched along with the question so the
    # answer can apply each fact: a dismissal question alone finds 제26조 (notice) but
    # not 제27조 (written notice) or 제28조 (the three-month deadline).
    articles: tuple[str, ...] = ()


@dataclass(frozen=True)
class Step:
    text: str
    basis: str = ""  # "근로기준법 제28조"
    deadline: str = ""  # "2027-01-16까지"
    # A calculator the screen can run with the person's wage: {"kind": "notice_pay"}
    # or {"kind": "severance", "start_date": …, "end_date": …}, {"kind": "court_fee"} (claim
    # amount asked on screen) or {"kind": "late_interest"} (calculators.py).
    calculator: dict[str, str] | None = None
    amount: dict[str, Any] | None = None  # the result, when the wage is known
    agencies: tuple[str, ...] = ()  # where the step is taken (agencies.py)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "basis": self.basis,
            "deadline": self.deadline,
            "calculator": self.calculator,
            "amount": self.amount,
            "agencies": list(self.agencies),
        }


@dataclass
class Plan:
    diagnosis: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    # Articles the rules rest on, searched with the question so they show as sources.
    articles: list[str] = field(default_factory=list)
    # "상대가 이렇게 말하면" cards (Pushback, pushback.PUSHBACKS): shown on screen, not given
    # to the answer model.
    pushbacks: list[Any] = field(default_factory=list)

    def fact_lines(self) -> list[str]:
        """The diagnosis as settled findings, then each step's computed deadline and
        amount, so the answer can state them (and the number check finds them backed)."""
        lines = [f"{RULE_PREFIX}{line}" for line in self.diagnosis]
        for step in self.steps:
            if step.deadline:
                lines.append(f"할 일 기한(계산): {step.text.split('.')[0]} — {step.deadline}")
            if step.amount:
                lines.append(f"금액(계산): {step.amount['label']} 약 {step.amount['amount']:,}원")
        return lines

    def text(self) -> str:
        """As read on screen: the diagnosis, then the numbered steps."""
        lines = [f"- {line}" for line in self.diagnosis]
        if self.steps:
            lines.append("할 일")
            for number, step in enumerate(self.steps, start=1):
                extra = ", ".join(part for part in (step.deadline, step.basis) if part)
                lines.append(f"{number}. {step.text}" + (f" ({extra})" if extra else ""))
        return "\n".join(lines)

    def help(self) -> list[dict[str, Any]]:
        """The bodies the steps name, then free legal counsel for anything else."""
        return [a.to_dict() for a in agencies([*(i for step in self.steps for i in step.agencies), "klac"])]

    def to_dict(self) -> dict[str, Any]:
        return {
            "diagnosis": list(self.diagnosis),
            "steps": [step.to_dict() for step in self.steps],
            "articles": list(self.articles),
            "agencies": self.help(),
            "pushbacks": [card.to_dict() for card in self.pushbacks],
        }

    def __bool__(self) -> bool:
        return bool(self.diagnosis or self.steps)


def _add_months(day: date, months: int) -> date:
    from legal_agentic_rag.case import add_months

    return add_months(day, months)


class Facts:
    """The case's facts with the parsing the rules need."""

    def __init__(self, facts: dict[str, str], message: str, today: str | None):
        self.values = facts
        self.message = message
        self.today = date.fromisoformat(today) if today else date.today()

    def get(self, fact_id: str) -> str | None:
        """The value, or None when it is missing or unknown."""
        value = self.values.get(fact_id)
        return None if value in (None, UNKNOWN) else value

    def day(self, fact_id: str) -> date | None:
        value = self.get(fact_id)
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            return None

    def says(self, *words: str) -> bool:
        return any(re.search(word, self.message) for word in words)

    def wage(self) -> int | None:
        value = self.get("monthly_wage")
        return int(value) if value and value.isdigit() and int(value) > 0 else None

    def months_worked(self, start_id: str, end_id: str, through: bool = False) -> int | None:
        """Whole months between two facts' days; through: the second is the last day
        worked and counts (case.months_through), as a day of leaving does."""
        from legal_agentic_rag.case import _months_between, months_through

        start, end = self.day(start_id), self.day(end_id)
        if not start or not end or end < start:
            return None
        return (months_through if through else _months_between)(start, end)[0]


LABOR_OFFICE = "사업장 관할 지방고용노동관서(고용노동부 누리집에서 온라인 진정 가능)"
# 소액사건심판규칙 제1조의2: claims of at most this much go to the small claims procedure.
SMALL_CLAIM_LIMIT = 30_000_000


def money_steps(amount: int | None, after: str = "") -> list[Step]:
    """The court track every money claim shares (unpaid wages, severance, a deposit, a
    loan): a payment order, the lawsuit it turns into on objection, then enforcement.
    after opens the first step ("진정으로 해결되지 않으면 "). The payment-order step carries the
    court-fee calculator (its result when the amount is known), the lawsuit step the
    late-interest calculator (D-71)."""
    from legal_agentic_rag.calculators import court_fee

    fee = court_fee(amount) if amount else None
    if amount is None:
        lawsuit = "상대방이 이의신청하면 소송으로 넘어갑니다. 금액이 3,000만원 이하라면 소액사건이라 절차가 빠르고 간단합니다."
    elif amount <= SMALL_CLAIM_LIMIT:
        lawsuit = f"상대방이 이의신청하면 소송으로 넘어갑니다. {amount:,}원은 3,000만원 이하라 소액사건이라 절차가 빠르고 간단합니다."
    else:
        lawsuit = (
            f"상대방이 이의신청하면 소송으로 넘어갑니다. {amount:,}원은 3,000만원이 넘어 일반 민사소송이니, "
            "대한법률구조공단에서 소송 지원을 받을 수 있는지 상담해 보세요."
        )
    return [
        Step(
            f"{after}법원에 지급명령을 신청하세요. 법정에 나가지 않고 서류로 진행되고, 상대방이 송달받고 2주 안에 "
            "이의신청하지 않으면 확정판결과 같은 효력이 생깁니다.",
            "민사소송법 제462조, 제470조, 제474조",
            calculator=None if fee else {"kind": "court_fee"},
            amount=fee.to_dict() if fee else None,
            agencies=("ecfs",),
        ),
        Step(lawsuit, "소액사건심판규칙 제1조의2", calculator={"kind": "late_interest"}, agencies=("ecfs", "klac")),
        Step(
            "지급명령이 확정되거나 판결을 받았는데도 주지 않으면 상대방 재산에 강제집행(압류)을 신청할 수 있습니다.",
            "민사집행법 제56조",
            agencies=("ecfs", "klac"),
        ),
    ]


def _amount(f: "Facts", fact_id: str) -> int | None:
    value = f.get(fact_id)
    return int(value) if value and value.isdigit() and int(value) > 0 else None


@dataclass(frozen=True)
class Pushback:
    says: str  # what the other side says, in their words
    reply: str  # the answer, in plain words
    basis: str = ""  # "주택임대차보호법 제4조 제2항"

    def to_dict(self) -> dict[str, Any]:
        return {"says": self.says, "reply": self.reply, "basis": self.basis}
