"""A housing lease contract (주택임대차계약서) read clause by clause for terms the law
sets aside or that often cost tenants money ("계약서 점검").

What a finding says is written here by hand, per rule, with the articles it rests on:
the model only says which clause a rule applies to, and must copy the words of the
clause it read; code checks the words are in that clause (verify.quoted_in), as the
source check does for answers. So a finding never states law the model made up, and
a clause the model misread shows the person their own words, which they can check.

Only the rules below are checked; a contract with no finding is not "safe", and the
screen says what was checked. The rules are a draft for the domain member (B: 전월세)
to review, like plan.py's.

The contract is not kept: it goes to the model with personal numbers hidden
(masking.py) and is not written to the audit log.
"""

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from legal_agentic_rag import llm
from legal_agentic_rag.masking import mask
from legal_agentic_rag.verify import quoted_in

logger = logging.getLogger(__name__)

MAX_CONTRACT_CHARS = 20000
MAX_CLAUSES = 80
# A clause shorter than this is a heading, not a term.
MIN_CLAUSE_CHARS = 6
# A signature line ("임대인 성명 홍길동 (인)"): no term, and a name and address the
# model does not need.
SIGNATURE = re.compile(r"\((?:인|서명|날인)\)\s*$")
MAX_SIGNATURE_CHARS = 80

LEASE_ACT = "주택임대차보호법"
CIVIL_ACT = "민법"


@dataclass(frozen=True)
class Basis:
    law: str
    article: str
    # A sentence of the article to mark, copied from its text; it is checked against
    # the article as stored and left out when not found.
    quote: str


@dataclass(frozen=True)
class Rule:
    id: str
    label: str
    severity: str  # "invalid" | "caution" | "check"
    look_for: str  # what the model is asked to find, in the contract's terms
    explanation: str
    action: str
    basis: tuple[Basis, ...]


STRONG_TERMS = Basis(LEASE_ACT, "제10조", "이 법에 위반된 약정(約定)으로서 임차인에게 불리한 것은 그 효력이 없다.")

RULES: tuple[Rule, ...] = (
    Rule(
        "renewal_waiver",
        "계약갱신요구권 포기",
        "invalid",
        "임차인이 계약갱신요구권을 포기하거나 행사하지 않기로 하는 조항, 계약 기간이 끝나면 갱신 없이 무조건 집을 비워야 한다는 조항",
        "임차인은 계약이 끝나기 6개월 전부터 2개월 전까지 갱신을 요구할 수 있고, 임대인은 법에 적힌 사유가 없으면 거절하지 못해요. "
        "이 권리를 미리 포기하게 하는 약정은 임차인에게 불리해서 효력이 없어요.",
        "서명 전이라면 이 조항을 빼 달라고 하세요. 이미 서명했어도 이 조항 때문에 갱신 요구를 못 하는 것은 아니에요.",
        (
            Basis(LEASE_ACT, "제6조의3", "임대인은 임차인이 제6조제1항 전단의 기간 이내에 계약갱신을 요구할 경우 정당한 사유 없이 거절하지 못한다."),
            STRONG_TERMS,
        ),
    ),
    Rule(
        "landlord_early_end",
        "임대인 마음대로 중도 해지",
        "invalid",
        "계약 기간 중이라도 임대인이 원하거나 집을 팔거나 직접 들어가 살게 되면 계약을 해지하거나 집을 비우라고 할 수 있다는 조항",
        "주택 임대차는 최소 2년이 보장돼요. 임차인이 잘못한 것이 없는데 임대인 사정만으로 기간 중에 나가게 하는 약정은 "
        "임차인에게 불리한 약정이라 효력이 없을 가능성이 커요.",
        "이 조항을 빼거나, 임대인 사정으로 나가야 할 때의 이사비·보상을 구체적으로 적어 달라고 하세요.",
        (
            Basis(LEASE_ACT, "제4조", "기간을 정하지 아니하거나 2년 미만으로 정한 임대차는 그 기간을 2년으로 본다."),
            STRONG_TERMS,
        ),
    ),
    Rule(
        "short_term",
        "2년보다 짧은 계약 기간",
        "check",
        "계약 기간을 2년보다 짧게(예: 1년, 6개월) 정한 조항",
        "2년보다 짧게 정해도 임차인은 2년 동안 살 수 있어요. 임차인이 원하면 적힌 짧은 기간으로 끝낼 수도 있어요. "
        "이 선택은 임차인만 할 수 있어요.",
        "기간이 끝날 때 더 살고 싶다면 2년이 보장된다는 점을 기억해 두세요.",
        (Basis(LEASE_ACT, "제4조", "다만, 임차인은 2년 미만으로 정한 기간이 유효함을 주장할 수 있다."),),
    ),
    Rule(
        "rent_increase",
        "보증금·월세 인상",
        "caution",
        "계약 기간 중이나 갱신할 때 임대인이 보증금이나 월세를 올릴 수 있다는 조항, 인상 비율이나 금액을 정해 둔 조항",
        "보증금·월세를 올려 달라는 청구는 계약하거나 올린 뒤 1년 안에는 할 수 없고, 한 번에 원래 금액의 20분의 1(5%)을 넘지 못해요. "
        "시·도 조례가 더 낮은 상한을 정할 수 있어요. 갱신요구로 갱신할 때도 이 범위 안에서만 올릴 수 있어요.",
        "인상 비율이 5%를 넘거나 1년 안에 올릴 수 있게 적혀 있다면 고쳐 달라고 하세요.",
        (
            Basis(LEASE_ACT, "제7조", "이 경우 증액청구는 임대차계약 또는 약정한 차임이나 보증금의 증액이 있은 후 1년 이내에는 하지 못한다."),
            Basis(LEASE_ACT, "제7조", "제1항에 따른 증액청구는 약정한 차임이나 보증금의 20분의 1의 금액을 초과하지 못한다."),
        ),
    ),
    Rule(
        "one_missed_rent",
        "월세 한 번 밀리면 해지",
        "invalid",
        "월세(차임)를 한 번(1기)만 밀리거나 며칠만 늦어도 임대인이 계약을 해지하거나 집을 비우게 할 수 있다는 조항",
        "임대인이 월세 연체로 계약을 해지할 수 있는 것은 밀린 금액이 2번 치 월세에 이르렀을 때예요. "
        "이보다 임차인에게 불리하게 정한 약정은 효력이 없어요.",
        "'2기 이상 연체 시'로 고쳐 달라고 하세요. 그래도 월세는 밀리지 않는 것이 안전해요.",
        (
            Basis(CIVIL_ACT, "제640조", "건물 기타 공작물의 임대차에는 임차인의 차임연체액이 2기의 차임액에 달하는 때에는 임대인은 계약을 해지할 수 있다."),
            Basis(CIVIL_ACT, "제652조", "규정에 위반하는 약정으로 임차인이나 전차인에게 불리한 것은 그 효력이 없다."),
        ),
    ),
    Rule(
        "no_move_in_report",
        "전입신고·확정일자 금지",
        "invalid",
        "임차인이 전입신고(주민등록 이전)나 확정일자를 하지 말라거나 미루라고 하는 조항, 대출 등을 이유로 일정 기간 전입하지 말라는 조항",
        "집에 들어가 살면서 전입신고까지 마쳐야 그다음 날부터 집주인 말고 다른 사람(새 집주인, 은행 등)에게도 임차권을 주장할 수 있어요. "
        "이를 막는 약정은 효력이 없을 가능성이 크고, 따르면 집이 경매로 넘어갈 때 보증금을 잃을 위험이 커요.",
        "이 조항이 있는 계약은 다시 생각해 보세요. 계약한다면 입주하는 날 바로 전입신고를 하고 확정일자도 받아 두세요.",
        (
            Basis(LEASE_ACT, "제3조", "임대차는 그 등기(登記)가 없는 경우에도 임차인(賃借人)이 주택의 인도(引渡)와 주민등록을 마친 때에는 그 다음 날부터 제삼자에 대하여 효력이 생긴다."),
            STRONG_TERMS,
        ),
    ),
    Rule(
        "deposit_after_new_tenant",
        "새 임차인이 와야 보증금 반환",
        "caution",
        "새 임차인이 들어오거나 다음 임차인의 보증금을 받아야 보증금을 돌려준다는 조항, 보증금 반환 날짜를 임대인이 정할 수 있다는 조항",
        "계약이 끝났는데 보증금을 아직 못 받았다면, 받을 때까지는 계약이 이어지는 것으로 봐요. "
        "보증금 돌려주기와 집 비워 주기는 서로 맞바꾸는 관계라서, 새 임차인이 구해질 때까지 반환을 미루는 약정은 보증금 받는 날을 불확실하게 만들어요.",
        "'계약 종료일에 보증금을 반환한다'로 고쳐 달라고 하세요.",
        (
            Basis(LEASE_ACT, "제4조", "임대차기간이 끝난 경우에도 임차인이 보증금을 반환받을 때까지는 임대차관계가 존속되는 것으로 본다."),
            Basis(CIVIL_ACT, "제536조", "쌍무계약의 당사자 일방은 상대방이 그 채무이행을 제공할 때 까지 자기의 채무이행을 거절할 수 있다."),
        ),
    ),
    Rule(
        "all_repairs_tenant",
        "모든 수리를 임차인이 부담",
        "caution",
        "보일러·누수·배관·전기 등 집의 수리나 수선 비용을 종류를 가리지 않고 모두 임차인이 부담한다는 조항",
        "집을 살 수 있는 상태로 유지할 의무는 원래 임대인에게 있어요. 전구 같은 작은 소모품은 임차인이 맡기로 정할 수 있지만, "
        "보일러 교체나 누수처럼 큰 수리까지 모두 떠넘기는 조항은 다툼이 되기 쉬워요.",
        "임차인이 맡을 수리의 범위(예: 소모품 교체)를 구체적으로 적고, 큰 수리는 임대인 부담으로 적어 달라고 하세요.",
        (Basis(CIVIL_ACT, "제623조", "임대인은 목적물을 임차인에게 인도하고 계약존속중 그 사용, 수익에 필요한 상태를 유지하게 할 의무를 부담한다."),),
    ),
    Rule(
        "restoration_excess",
        "과도한 원상복구",
        "caution",
        "집을 비울 때 도배·장판·청소 등을 새것으로 해 놓아야 한다거나, 원상복구 비용을 정한 금액만큼 보증금에서 뺀다는 조항",
        "임차인은 나갈 때 집을 원래 상태로 돌려놓아야 해요. 다만 이는 임차인이 바꾸거나 망가뜨린 것을 되돌리는 것이고, "
        "오래 살아 생긴 자연스러운 낡음까지 새것으로 해 놓을 의무로 보지 않는 경우가 많아요.",
        "입주할 때 집 상태를 날짜가 남는 사진으로 남기고, 보증금에서 뺄 수 있는 항목과 기준을 구체적으로 적어 달라고 하세요.",
        (
            Basis(CIVIL_ACT, "제654조", "제610조제1항, 제615조 내지 제617조의 규정은 임대차에 이를 준용한다."),
            Basis(CIVIL_ACT, "제615조", "차주가 차용물을 반환하는 때에는 이를 원상에 회복하여야 한다."),
        ),
    ),
    Rule(
        "heavy_penalty",
        "보증금 몰수·과도한 위약금",
        "caution",
        "임차인이 계약을 어기거나 중간에 나가면 보증금을 돌려주지 않는다(몰수)거나, 큰 위약금이나 남은 기간 월세 전부를 내야 한다는 조항",
        "계약을 어겼을 때 낼 돈을 미리 정할 수는 있지만, 그 금액이 부당하게 많으면 법원이 줄일 수 있어요.",
        "위약금이 계약금 수준을 넘거나 보증금 전부를 가져가게 적혀 있다면 금액을 낮춰 달라고 하세요.",
        (Basis(CIVIL_ACT, "제398조", "손해배상의 예정액이 부당히 과다한 경우에는 법원은 적당히 감액할 수 있다."),),
    ),
    Rule(
        "implied_renewal_no_exit",
        "자동 연장 뒤 중간 해지 제한",
        "invalid",
        "계약이 자동으로 연장(묵시적 갱신)되거나 갱신된 뒤에 임차인이 중간에 나가려면 위약금을 내거나 남은 기간을 채워야 한다는 조항",
        "계약이 자동으로 연장된 뒤에는 임차인이 언제든지 해지를 알릴 수 있고, 알린 날부터 3개월이 지나면 해지돼요. "
        "갱신요구로 갱신된 경우도 같아요. 이를 막는 약정은 임차인에게 불리해서 효력이 없어요.",
        "이 조항을 빼 달라고 하세요. 연장된 뒤 나가야 할 때는 3개월 전에 해지를 알리면 돼요.",
        (
            Basis(LEASE_ACT, "제6조의2", "제6조제1항에 따라 계약이 갱신된 경우 같은 조 제2항에도 불구하고 임차인은 언제든지 임대인에게 계약해지(契約解止)를 통지할 수 있다."),
            Basis(LEASE_ACT, "제6조의2", "제1항에 따른 해지는 임대인이 그 통지를 받은 날부터 3개월이 지나면 그 효력이 발생한다."),
            STRONG_TERMS,
        ),
    ),
)
RULES_BY_ID = {rule.id: rule for rule in RULES}

SEVERITY_LABELS = {
    "invalid": "효력이 없을 가능성이 큰 조항",
    "caution": "임차인에게 불리할 수 있는 조항",
    "check": "알아 두면 좋은 조항",
}
SEVERITY_ORDER = {"invalid": 0, "caution": 1, "check": 2}

# Where a new clause starts: "제3조", "3.", "3)", "①", "특약", a bullet.
CLAUSE_START = re.compile(r"^\s*(?:제\s*\d+\s*조(?:\s*의\s*\d+)?|\d{1,2}\s*[.)]|\(\d{1,2}\)|[①-⑳]|[-•·*▪◦○□■]\s|특\s*약|\[?특약)")


@dataclass
class Clause:
    number: int
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"number": self.number, "text": self.text}


def split_clauses(text: str) -> list[Clause]:
    """The contract cut into clauses: a line that starts like a clause ("제3조", "3.",
    "①", "특약", a bullet) starts one, and the lines after it belong to it. A blank
    line also ends a clause, so pasted paragraphs without numbers are each their own.
    Lines too short to be a term and signature lines are dropped."""
    clauses: list[list[str]] = []
    current: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if not stripped:
            if current:
                clauses.append(current)
                current = []
            continue
        if CLAUSE_START.match(stripped) and current:
            clauses.append(current)
            current = []
        current.append(stripped)
    if current:
        clauses.append(current)
    joined = [" ".join(lines) for lines in clauses]
    kept = [
        clause
        for clause in joined
        if len(re.sub(r"\s", "", clause)) >= MIN_CLAUSE_CHARS
        and not (SIGNATURE.search(clause) and len(clause) <= MAX_SIGNATURE_CHARS)
    ]
    return [Clause(number, clause) for number, clause in enumerate(kept[:MAX_CLAUSES], start=1)]


SYSTEM = (
    "당신은 주택 임대차 계약서를 임차인 편에서 읽는 검토자입니다. 주어진 점검 항목에 해당하는 조항만 찾습니다. "
    "법률 설명은 쓰지 않고, 어느 조항이 어느 항목에 해당하는지와 그 근거가 되는 조항 문구만 적습니다."
)

PROMPT = """아래는 주택 임대차 계약서를 조항별로 나누어 번호를 붙인 것입니다. 점검 항목 각각에 해당하는 조항을 찾아 JSON으로만 답하세요.

{{"findings": [{{"clause": 조항 번호, "rule": "항목 id", "quote": "그 조항에서 해당 내용을 말하는 부분"}}, ...]}}

- quote에는 조항의 문구를 한 글자도 고치지 말고 그대로 옮기세요(띄어쓰기 포함). 요약하거나 바꿔 쓰면 인정되지 않습니다.
- 조항의 내용이 항목에 분명히 해당할 때만 넣으세요. 비슷한 낱말이 있어도 내용이 다르면 넣지 마세요. 예: "임차인은 2년 이상 거주할 수 있다"는 계약갱신요구권 포기가 아닙니다.
- 임차인에게 유리하거나 법과 같은 내용(예: "2기 이상 연체 시 해지할 수 있다")은 넣지 마세요.
- 한 조항이 여러 항목에 해당하면 각각 넣으세요. 해당하는 조항이 없으면 {{"findings": []}}로 답하세요.

점검 항목:
{rules}

계약서 조항:
{clauses}"""


def _prompt(clauses: list[Clause]) -> str:
    rules = "\n".join(f"- {rule.id}: {rule.look_for}" for rule in RULES)
    shown = "\n".join(f"[{clause.number}] {mask(clause.text)}" for clause in clauses)
    return PROMPT.format(rules=rules, clauses=shown)


def parse_findings(content: str | None, clauses: list[Clause]) -> list[dict[str, Any]]:
    """The findings the model gave whose clause and rule exist and whose quote is in
    that clause (as sent, with personal numbers hidden): one per clause and rule."""
    try:
        data = json.loads(content or "")
    except json.JSONDecodeError:
        return []
    picks = data.get("findings") if isinstance(data, dict) else None
    if not isinstance(picks, list):
        return []
    by_number = {clause.number: clause for clause in clauses}
    seen: set[tuple[int, str]] = set()
    findings = []
    for pick in picks:
        if not isinstance(pick, dict):
            continue
        number, rule_id, quote = pick.get("clause"), pick.get("rule"), str(pick.get("quote") or "").strip()
        if not isinstance(number, int) or number not in by_number or rule_id not in RULES_BY_ID:
            continue
        if (number, rule_id) in seen:
            continue
        clause = by_number[number]
        if not (quoted_in(quote, mask(clause.text)) or quoted_in(quote, clause.text)):
            logger.info("Contract finding dropped: quote not in clause %s (%s)", number, rule_id)
            continue
        seen.add((number, rule_id))
        findings.append({"clause": number, "rule": rule_id, "quote": quote})
    return findings


def _basis(rule: Rule, chunk_store: Any | None) -> list[dict[str, Any]]:
    """The rule's articles as stored: text, link and date, with the sentence to mark
    when it is in the text. Without a chunk store, names only."""
    shown: dict[tuple[str, str], dict[str, Any]] = {}
    for basis in rule.basis:
        key = (basis.law, basis.article)
        if key not in shown:
            records = chunk_store.find_article(basis.law, basis.article) if chunk_store is not None else []
            record = records[0] if records else None
            metadata = record["metadata"] if record else {}
            shown[key] = {
                "law": basis.law,
                "article": basis.article,
                "text": record["text"] if record else "",
                "source_url": metadata.get("source_url", ""),
                "effective_date": metadata.get("effective_date", ""),
                "quotes": [],
            }
        entry = shown[key]
        if entry["text"] and quoted_in(basis.quote, entry["text"]):
            entry["quotes"].append(basis.quote)
    return list(shown.values())


def rule_dict(rule: Rule) -> dict[str, Any]:
    return {"id": rule.id, "label": rule.label, "severity": rule.severity}


def check_contract(text: str, client: Any, model: str, chunk_store: Any | None = None) -> dict[str, Any]:
    """{"clauses", "findings" (worst first, then in contract order), "rules" checked}.
    Raises ValueError for a text with no clause to read."""
    clauses = split_clauses(text[:MAX_CONTRACT_CHARS])
    if not clauses:
        raise ValueError("No clause to read")
    content = llm.ask_json(client, model, _prompt(clauses), SYSTEM)
    findings = []
    for pick in parse_findings(content, clauses):
        rule = RULES_BY_ID[pick["rule"]]
        findings.append(
            {
                **pick,
                "label": rule.label,
                "severity": rule.severity,
                "severity_label": SEVERITY_LABELS[rule.severity],
                "explanation": rule.explanation,
                "action": rule.action,
                "basis": _basis(rule, chunk_store),
            }
        )
    findings.sort(key=lambda finding: (SEVERITY_ORDER[finding["severity"]], finding["clause"]))
    return {
        "clauses": [clause.to_dict() for clause in clauses],
        "findings": findings,
        "rules": [rule_dict(rule) for rule in RULES],
        "truncated": len(text) > MAX_CONTRACT_CHARS,
    }
