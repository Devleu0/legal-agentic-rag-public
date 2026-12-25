"""A case: what the person is dealing with, and the facts that decide the answer.

A question like "사장님이 문자로 내일부터 나오지 말래요" has no single answer: notice
of dismissal (근로기준법 제26조) does not apply under three months of service, and the
dismissal rules (제23조, 제27조, 제28조) only in workplaces of five or more. So before
answering, the agent recognizes the issue, asks once for the facts that issue turns
on, and answers with them.

The screen keeps the case and sends it back with every message; the server keeps
no case. The audit log does record each question and answer as for any query, so
a first message with personal details is kept there (see AUDIT_RETENTION_DAYS).

The facts are written by hand per domain (전월세, 임금·해고, 받을 돈, 과태료·행정처분)
and shared by the issues; each issue, with the facts it asks, is a module in issues/.
A question that matches no issue is answered as before, without asking.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from legal_agentic_rag import llm
from legal_agentic_rag.issues import MODULES
from legal_agentic_rag.issues.common import Issue
from legal_agentic_rag.scope import commercial_lease, commercial_place, scope_notice

logger = logging.getLogger(__name__)

# Questions asked in one round; one round per case, then the agent answers with
# what it has, so a person is never questioned more than once before an answer.
MAX_QUESTIONS = 3


@dataclass(frozen=True)
class Fact:
    id: str
    label: str  # as shown among the known facts: "계약 종료일"
    question: str  # as asked: "계약이 끝나는(끝난) 날짜가 언제인가요?"
    why: str  # why the answer depends on it, shown under the question
    kind: str  # "date" | "yes_no" | "number" | "choice"
    options: tuple[str, ...] = ()


FACTS = {
    fact.id: fact
    for fact in (
        # 전월세
        Fact("contract_end", "계약 종료일", "임대차 계약이 끝나는(또는 끝난) 날짜가 언제인가요?",
             "계약이 끝났는지에 따라 지금 보증금을 돌려 달라고 할 수 있는지가 달라져요.", "date"),
        Fact("moved_out", "이사 여부", "이미 그 집에서 이사(전출)했나요?",
             "이사 전에 해 둬야 보증금을 먼저 돌려받을 권리가 유지되는 절차가 있어요.", "yes_no"),
        Fact("registered", "전입신고·확정일자", "전입신고와 확정일자를 받아 두었나요?",
             "둘 다 있어야 집이 경매로 넘어가도 보증금을 먼저 돌려받을 수 있어요.", "yes_no"),
        Fact("deposit", "보증금", "보증금은 얼마인가요?",
             "금액에 따라 최우선변제 대상인지, 어떤 소송 절차를 쓰는지가 달라져요.", "number"),
        Fact("renewal_used", "갱신요구권 사용", "전에 계약갱신요구권을 쓴 적이 있나요?",
             "갱신요구권은 한 번만 쓸 수 있어요.", "yes_no"),
        # 임금·해고
        Fact("workplace_size", "사업장 인원", "회사(사업장)에서 일하는 사람은 몇 명인가요?",
             "5명 이상인지에 따라 부당해고 규정을 적용받는지가 달라져요.", "choice",
             ("5명 이상", "4명 이하", "모르겠어요")),
        Fact("start_date", "입사일", "처음 일을 시작한 날짜가 언제인가요?",
             "3개월 미만이면 해고 예고 규정이 적용되지 않고, 1년 이상이어야 퇴직금이 생겨요.", "date"),
        # The day of notice, not the day it takes effect: the deadline counted from the
        # earlier day is the safe one.
        Fact("dismissal_date", "해고 통보일", "해고를 통보받은 날은 언제인가요?",
             "부당해고 구제신청은 해고된 날부터 3개월 안에 해야 해요. 안전하게 통보받은 날부터 셉니다.", "date"),
        Fact("written_notice", "서면 통지", "해고 사유와 날짜를 서면(문서)으로 받았나요?",
             "해고 사유와 시기를 서면으로 알리지 않은 해고는 효력이 없어요.", "yes_no"),
        Fact("still_employed", "재직 여부", "지금도 그 회사에 다니고 있나요?",
             "퇴사했다면 회사는 퇴사 후 14일 안에 임금을 모두 줘야 해요.", "yes_no"),
        Fact("unpaid_amount", "못 받은 금액", "받지 못한 임금은 모두 얼마인가요?",
             "금액에 따라 진정, 소액 소송 등 쓸 수 있는 절차가 달라져요.", "number"),
        Fact("end_date", "퇴사일", "퇴사한(또는 퇴사할) 날짜가 언제인가요?",
             "계속 일한 기간이 1년 이상이어야 퇴직금을 받을 수 있어요.", "date"),
        # Never decisive, so listed last and rarely asked; read when the person says
        # it, and then the steps carry amounts (calculators.py).
        Fact("monthly_wage", "월급(세전)", "월급(세전)은 얼마인가요?",
             "해고예고수당과 퇴직금을 금액으로 계산할 수 있어요.", "number"),
        Fact("weekly_hours", "주 근무시간", "일주일에 보통 몇 시간 일했나요?",
             "주 15시간 미만이면 퇴직금 대상이 아니에요.", "choice",
             ("15시간 이상", "15시간 미만", "모르겠어요")),
        # 받을 돈 (빌려준 돈)
        Fact("due_date", "갚기로 한 날", "상대방이 돈을 갚기로 한 날이 언제인가요?",
             "갚기로 한 날이 지나야 갚으라고 청구할 수 있고, 그날부터 시효 기간을 셉니다.", "date"),
        Fact("claim_amount", "받을 돈", "받아야 할 돈은 모두 얼마인가요?",
             "3,000만원 이하면 간단한 소액사건 절차를 쓸 수 있어요.", "number"),
        Fact("has_proof", "증거", "차용증, 계좌 이체 내역, 문자처럼 빌려준 사실을 보여 줄 자료가 있나요?",
             "지급명령이나 소송에서는 빌려준 사실과 갚기로 한 약속을 보여 줘야 해요.", "yes_no"),
        # 과태료·행정처분
        Fact("disposition_kind", "처분 종류", "받은 것이 과태료인가요, 아니면 영업정지·허가취소·과징금 같은 처분인가요?",
             "과태료와 그 밖의 처분은 다투는 절차와 기한이 달라요.", "choice",
             ("과태료", "그 밖의 처분", "모르겠어요")),
        Fact("notice_date", "통지 받은 날", "처분 통지(고지서)를 받은 날이 언제인가요?",
             "다툴 수 있는 기한은 통지를 받은 날부터 셉니다.", "date"),
        Fact("issuer", "처분한 기관", "처분한 기관은 어디인가요?",
             "처분한 기관에 따라 행정심판을 맡는 위원회가 달라요.", "choice",
             ("시·군·구청", "그 밖의 기관", "모르겠어요")),
    )
}

# One per module in issues/, in its order: keyword detection takes the first on a tie.
ISSUES = tuple(module.ISSUE for module in MODULES)
ISSUES_BY_ID = {issue.id: issue for issue in ISSUES}
UNKNOWN = "모르겠어요"
# As long as a message may be (main.CaseRequest.message).
MAX_QUESTION_CHARS = 4000

# Searched with a shop or office lease question, which no issue takes (scope.py):
# who the act covers, the deposit, renewal and 권리금.
COMMERCIAL_LEASE_ARTICLES = (
    "상가건물 임대차보호법 제2조",
    "상가건물 임대차보호법 제10조",
    "상가건물 임대차보호법 제6조",
    "상가건물 임대차보호법 제10조의4",
)


# Debts the person owes, not money they lent: the loan case's steps are a lender's. They
# count only when nothing says the money is owed to the person ("빌려줬는데 대출 받아서
#갚겠다더니", "친구가 저한테 진 빚").
BORROWER = re.compile(r"대출|카드\s?(?:값|대금)|빚을|빚이|사채|할부금|이자를\s?못")
LENDER = re.compile(r"빌려\s?준|빌려\s?줬|꿔\s?준|꿔\s?줬|대여금|차용증|(?:저|나)한테|제게|받을\s?돈")
# Bills with appeal routes of their own: taxes (국세기본법, 지방세기본법), health
# insurance and pension (their dispute committees) and a building's management fee (a
# private charge). The disposition case would send them to 행정심판 or a 과태료 objection.
NOT_DISPOSITION = re.compile(
    r"[가-힣]*세\s?고지서|재산세|자동차세|지방세|국세|소득세|부가세|부가가치세|종합부동산세|취득세|"
    r"건강\s?보험료|국민\s?연금|관리비|관리\s?사무소"
)
# A police ticket for a traffic offence is a 범칙금 (도로교통법 통고처분), unless the person
# says it is a 과태료, as a camera-caught violation is.
POLICE_TICKET = re.compile(r"범칙금|통고\s?처분|신호\s?위반|딱지")
# Asking about a support program is not a dispute: "전세보증금 반환보증 보증료를 지원받으려면"
# named 보증금 and 반환 and got the deposit case's seven steps (live test R1, 2026-10-30).
# It is one again when the person says the money is withheld.
SUPPORT = re.compile(r"지원\s?(?:받|금|을\s?받|대상|조건|제도|사업|해\s?주|이\s?있)|보조금|보증료|장려금|바우처")
WITHHELD = re.compile(
    r"(?:못|안)\s?(?:돌려|받|줘|준|주)|돌려\s?주지\s?않|돌려받지|주지\s?않|반환[을이]?\s?(?:거부|안\s?되|못)|거절|나가라|미반환"
)
# Asking what a fine is or how much, not contesting one: "길고양이에게 밥을 주면 과태료가
# 얼마인가요?" got asked for the day of notice (live test S1). Received or contested, it is.
FINE_QUESTION = re.compile(r"얼마|대상인가|대상이\s?(?:되|돼|인)|부과\s?기준|무엇이|어떤\s?경우|어떤\s?행위")
RECEIVED = re.compile(
    r"받았|받은|날아|나왔|통보|당했|부과\s?됐|부과\s?되었|부과받|문자가?\s?왔|왔어|고지서|통지|다투|이의|억울|취소|"
    r"감경|안\s?(?:댔|했)"
)


# Words that place a matter in a home lease. The lease issues' own words are everyday
# ones (돌려받, 반환, 갱신, 나가라): "친구한테 빌려준 돈을 못 돌려받고 있어요" was asked for a
# contract's end and 전입신고, "사장님이 내일부터 나가라고 했어요" for a renewal, and so
# were a driving licence's and a visa's 갱신 (test of 2026-11-10).
LEASE_SETTING = re.compile(
    r"보증금|전세|월세|임대|임차|세입|집주인|건물주|계약|이사|원룸|투룸|빌라|아파트|오피스텔|주택|"
    r"(?:우리|사는|살던)\s?집|집에서|방을|살고|살았|사는데|거주|전입"
)
# ... unless the words are about a job: "회사에서 나가라는데 계약직이에요".
JOB_SETTING = re.compile(r"회사|사장|직장|근로|근무|직원|상사|점장|해고|월급|임금|퇴직")


def _fits(issue: Issue, text: str) -> bool:
    """False when the issue's steps do not apply to what the text is about: a 전월세 issue
    for a shop or office (상가건물 임대차보호법 applies, not 주택임대차보호법), the loan case
    for someone's own debt, the disposition case for a tax, insurance, fee or 범칙금."""
    if issue.domain == "lease":
        return not commercial_place(text)
    if issue.domain == "money":
        return not BORROWER.search(text) or bool(LENDER.search(text))
    if issue.domain == "admin":
        police = POLICE_TICKET.search(text) and "과태료" not in text
        return not NOT_DISPOSITION.search(text) and not police
    return True


def _asks_about(issue: Issue, text: str) -> bool:
    """A question about the subject rather than the person's own dispute: a support
    program near a lease's words, or what a fine is or costs. Only keyword detection skips
    these; a model's classification and a follow-up in an open case are left as they are,
    so "과태료가 나왔는데 얼마 내야 해요?" in a fine case keeps its facts."""
    if issue.domain == "lease":
        return bool(SUPPORT.search(text)) and not WITHHELD.search(text)
    if issue.domain == "admin":
        return bool(FINE_QUESTION.search(text)) and not RECEIVED.search(text)
    return False


def _placed(issue: Issue, text: str) -> bool:
    """A lease issue's keywords count only in words that name a lease (LEASE_SETTING) and
    are not about a job. Only keyword detection asks this: a follow-up in an open case
    ("그럼 소송 비용은요?") names no lease and still belongs to it."""
    if issue.domain != "lease":
        return True
    job_only = JOB_SETTING.search(text) and not re.search(r"보증금|전세|월세|집주인|세입|임대|임차", text)
    return bool(LEASE_SETTING.search(text)) and not job_only


def detect_issue(text: str) -> Issue | None:
    """The issue whose keywords the text names most; the first listed on a tie."""
    compact = re.sub(r"\s+", " ", text)
    scored = [
        (sum(keyword in compact for keyword in issue.keywords), index, issue)
        for index, issue in enumerate(ISSUES)
        if _fits(issue, compact) and _placed(issue, compact) and not _asks_about(issue, compact)
    ]
    best = max(scored, key=lambda item: (item[0], -item[1]))
    return best[2] if best[0] > 0 else None


# What the person asks to be made for them, read in the same call that reads the issue or
# the facts (no call of its own): "document" a letter or form drafted, "contract_check" a
# lease looked over. A regex on the words ("내용증명 작성해 줘") sent real questions such
# as "내용증명 보내면 효력 있나요?" away from their answer (D-75).
WANTS = ("document", "contract_check")
WANTS_RULE = """- wants: 내용증명·신청서·진정서·지급명령 신청서 같은 문서를 써 달라고 하면 "document", 계약서 조항을 점검·검토해 달라고 하면 "contract_check"입니다.
  그 문서나 점검에 대해 묻기만 하는 것("내용증명 보내면 효력 있나요?", "계약서에 꼭 넣어야 할 게 뭔가요?")은 null입니다."""


def _wants(data: Any) -> str | None:
    value = data.get("wants") if isinstance(data, dict) else None
    return value if value in WANTS else None


# Each issue's line is its module's CLASSIFY_HINT.
CLASSIFY_PROMPT = """사용자의 말이 아래 쟁점 중 하나에 대한 자기 사건 이야기인지 판단하고, 사용자가 무엇을 원하는지 읽어 JSON으로만 답하세요:
{"issue": "쟁점 id" 또는 null, "wants": "document" 또는 "contract_check" 또는 null}
""" + WANTS_RULE + """
- 사용자가 그 일을 직접 겪고 있을 때만 고르세요. 법 일반에 대한 질문이나 다른 문제면 null입니다.
- deposit_return, renewal은 사람이 사는 집의 임대차만입니다. 가게·상가·점포·사무실·매장, 카페·식당·미용실·학원처럼 영업하는 곳의 임대차나 권리금 문제는 null입니다.
- 지원금·보조금·보증료 지원 같은 지원 제도의 조건을 묻는 것, 어떤 행위가 과태료 대상인지나 과태료가 얼마인지 일반적으로 묻는 것은 분쟁이 아니니 null입니다. 받은 고지서나 돌려받지 못한 돈이 있으면 그 쟁점입니다.
쟁점:
""" + "\n".join(f"- {module.ISSUE.id}: {module.CLASSIFY_HINT}" for module in MODULES)


def classify_issue(message: str, client: Any, model: str) -> "tuple[Issue | None, str | None]":
    """The issue a model reads in the message, when no keyword matched ("점장이 이번 주까지만
    나오라고 했어요" names no word of the dismissal list), and what the person wants made
    (WANTS). (None, None) on any failure."""
    try:
        data = json.loads(llm.ask_json(client, model, message, CLASSIFY_PROMPT))
    except Exception as error:
        logger.warning("Issue classification failed: %s", type(error).__name__)
        return None, None
    if not isinstance(data, dict):
        return None, None
    return ISSUES_BY_ID.get(data.get("issue")), _wants(data)


def normalize_value(fact: Fact, value: Any) -> str | None:
    """A fact's value as stored: ISO date, "네"/"아니요", digits in won, or an option.
    None when the value does not fit the fact."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in (UNKNOWN, "unknown", "모름"):
        return UNKNOWN
    if fact.kind == "date":
        match = re.fullmatch(r"(\d{4})[-./년\s]*(\d{1,2})[-./월\s]*(\d{1,2})일?", text)
        # A year far off (9999) overflowed the deadlines counted from it: a 500.
        if not match or not 1900 <= int(match.group(1)) <= 2100:
            return None
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            return None
    if fact.kind == "yes_no":
        if text.lower() in ("네", "예", "yes", "true", "했어요", "했음", "o"):
            return "네"
        if text.lower() in ("아니요", "아니오", "no", "false", "안 했어요", "안했어요", "x"):
            return "아니요"
        return None
    if fact.kind == "number":
        won = _won(text)
        return won if won and int(won) > 0 else None
    if fact.kind == "choice":
        return text if text in fact.options else None
    return None


# Amounts as people type them into the "예: 5000만" field: "약 300만원" and "1.5억" read as
# nothing and the fact was dropped, "1억 2천" as 100,002,000 and "삼천만원" as 10,000,000
# (2026-11-10).
_HANGUL_DIGITS = str.maketrans("일이삼사오육칠팔구", "123456789")
_ABOUT = re.compile(r"^(?:약|대략|한|거의)|(?:정도|쯤|가량|남짓|이상|이하)$")
# Longer than any sum of money: int() refuses very long digit strings with an error.
_MAX_DIGITS = 15


def _digits(text: str) -> bool:
    """ASCII digits only: "²" is a digit to str.isdigit and an error to int()."""
    return text.isascii() and text.isdigit()


def _won(text: str) -> str | None:
    """"3억 2천만원", "500만", "1,200,000원", "1.5억", "1억 2천", "약 삼천만원" → digits in won."""
    compact = _ABOUT.sub("", _ABOUT.sub("", text.replace(",", "").replace(" ", ""))).removesuffix("원")
    if _digits(compact):
        return compact if len(compact) <= _MAX_DIGITS else None
    compact = compact.translate(_HANGUL_DIGITS)
    if not re.fullmatch(r"[\d.억만천백십]+", compact) or len(compact) > _MAX_DIGITS:
        return None
    total, rest, had_eok = 0.0, compact, False
    for unit, size in (("억", 10**8), ("만", 10**4)):
        if unit in rest:
            head, rest = rest.split(unit, 1)
            total += _small(head) * size
            had_eok = had_eok or unit == "억"
    if rest:
        # "1억 2천", "2억 5000": what follows 억 with no 만 is said in 만.
        total += _small(rest) * (10**4 if had_eok and "만" not in compact else 1)
    return str(round(total)) if total > 0 else None


def _small(text: str) -> float:
    """"3천", "2천5백", "3.5천", "500", "1.5" → a number below 10,000 (times its unit)."""
    if _digits(text):
        return int(text)
    if re.fullmatch(r"\d+\.\d+", text):
        return float(text)
    total = 0.0
    for unit, size in (("천", 1000), ("백", 100), ("십", 10)):
        if unit in text:
            head, text = text.split(unit, 1)
            # "3.5천만" is 3,500만: a decimal before the unit counts, not just whole digits.
            count = float(head) if re.fullmatch(r"\d+(\.\d+)?", head) else 1
            total += count * size
    return total + (int(text) if _digits(text) else 0)


EXTRACT_PROMPT = """사용자의 말에서 아래 사실 중 사용자가 직접 말한 것만 뽑고, 사용자가 무엇을 원하는지 읽어 JSON으로만 답하세요:
{"facts": {"사실 id": {"value": 값, "quote": "그 값을 읽은 사용자의 말 그대로"}, ...}, "wants": "document" 또는 "contract_check" 또는 null}
""" + WANTS_RULE + """
- 말하지 않은 사실은 넣지 마세요. 추측하거나 계산해서 채우지 마세요. 모른다고 직접 말하지 않았으면 "모르겠어요"도 넣지 마세요.
- 날짜는 YYYY-MM-DD로 쓰세요. "어제", "지난달 10일"처럼 하루로 정해지는 상대적인 날짜만 오늘 날짜를 기준으로 바꾸세요.
  "3개월쯤 전", "작년 여름"처럼 하루로 정해지지 않는 표현은 넣지 마세요.
- 네/아니요 사실은 "네" 또는 "아니요"로, 금액은 원 단위 숫자로, 선택지가 있는 사실은 선택지 중 하나로 쓰세요.
- dismissal_date는 해고를 통보받은 날입니다. "어제 문자로 내일부터 나오지 말래요"면 어제 날짜입니다.
- 금액은 그 사실이 묻는 금액만 쓰세요. "보증금 1억 중에 7천만원만 준대요"에서 보증금은 1억입니다.
오늘 날짜: {today}
사실 목록:
{facts}"""


# Words that pin down one day: "10월 16일", "2026-10-16", "어제", "지난주 금요일";
# not a count of days ("14일이 지났는데", "30일분").
DAY_WORDS = re.compile(
    r"\d{1,2}\s*일(?!\s*(?:이|가)?\s*(?:지나|지났|넘|동안|째|간|이상|이내|안에|만에|분))|"
    r"\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2}|\d{1,2}\s*[./]\s*\d{1,2}|"
    r"어제|오늘|그제|그저께|엊그제|내일|모레|[월화수목금토일]요일|말일|월말"
)
YEAR_WORDS = re.compile(r"\d{4}\s*[-./년]|\d{2}\s*년")
RELATIVE_YEARS = {"재작년": -2, "작년": -1, "올해": 0, "금년": 0, "내년": 1, "후년": 2}


def extract_facts(
    message: str, issue: Issue, client: Any, model: str, today: str | None = None
) -> tuple[dict[str, str], str | None]:
    """Facts of the issue the person stated in their own words, and what they want made
    (WANTS); ({}, None) on any failure."""
    listing = "\n".join(
        f"- {fact.id} ({fact.kind}{': ' + ' / '.join(fact.options) if fact.options else ''}): {fact.question}"
        for fact in (FACTS[fact_id] for fact_id in issue.facts)
    )
    prompt = EXTRACT_PROMPT.replace("{today}", today or date.today().isoformat()).replace("{facts}", listing)
    try:
        data = json.loads(llm.ask_json(client, model, message, prompt))
    except Exception as error:  # the case goes on without these facts
        logger.warning("Fact extraction failed: %s", type(error).__name__)
        return {}, None
    found = data.get("facts") if isinstance(data, dict) else None
    values = {}
    for fact_id, item in (found if isinstance(found, dict) else {}).items():
        value, quote = (item.get("value"), str(item.get("quote") or "")) if isinstance(item, dict) else (item, "")
        # Only facts read from words the person wrote: given "계약이 끝났는데 보증금을
        # 못 준대요", the model also answered "이사했다".
        if not (quote and _compact(quote) in _compact(message)):
            continue
        # A date only from words that name a day: told "일한 지 3개월쯤", the model
        # still wrote a start date three months back, and the agent never asked.
        if fact_id in FACTS and FACTS[fact_id].kind == "date":
            if not DAY_WORDS.search(quote):
                continue
            value = _near_year(value, quote, today)
        values[fact_id] = value
    # "모르겠어요" counts only when picked on screen; read from free text it is
    # usually a fact the person never mentioned, and it would stop the question.
    return {k: v for k, v in clean_facts(values, issue).items() if v != UNKNOWN}, _wants(data)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _near_year(value: Any, quote: str, today: str | None) -> Any:
    """Told "8월 31일" or even "올해 12월 31일", the model wrote 2023. "올해", "내년"
    and the like are counted from today in code; a date whose words name no year is
    put in the current year when the model's year is far off."""
    match = re.fullmatch(r"(\d{4})-(\d{2}-\d{2})", str(value).strip())
    if not match or YEAR_WORDS.search(quote):
        return value
    this_year = int((today or date.today().isoformat())[:4])
    for word, offset in RELATIVE_YEARS.items():
        if word in quote:
            return f"{this_year + offset}-{match.group(2)}"
    return value if abs(int(match.group(1)) - this_year) <= 1 else f"{this_year}-{match.group(2)}"


def clean_facts(values: dict[str, Any], issue: Issue | None = None) -> dict[str, str]:
    """Only known facts (of the issue, when given) with values that fit them."""
    allowed = set(issue.facts) if issue else set(FACTS)
    cleaned = {}
    for fact_id, value in values.items():
        if isinstance(fact_id, str) and fact_id in allowed:
            normalized = normalize_value(FACTS[fact_id], value)
            if normalized is not None:
                cleaned[fact_id] = normalized
    return cleaned


@dataclass
class Case:
    issue: str
    question: str  # the first message, which retrieval searches with
    facts: dict[str, str] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)
    rounds: int = 0
    answered: bool = False
    # What the person asked to be made (WANTS), read from the first message: kept while
    # the case asks for facts, so the answer brings the draft forward.
    wants: str | None = None

    @property
    def issue_spec(self) -> Issue:
        return ISSUES_BY_ID[self.issue]

    def missing(self) -> list[Fact]:
        return [FACTS[f] for f in self.issue_spec.facts if f not in self.facts and f not in self.asked]

    def fact_lines(self, today: str | None = None) -> list[str]:
        """"계약 종료일: 2026-09-30" for each fact known, in the issue's order, then the
        periods and deadlines worked out from them (derived_lines)."""
        return [
            f"{FACTS[fact_id].label}: {self.facts[fact_id]}"
            for fact_id in [*self.issue_spec.facts, *sorted(set(self.facts) - set(self.issue_spec.facts))]
            if fact_id in self.facts
        ] + derived_lines(self.facts, today)

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue": self.issue,
            "issue_label": self.issue_spec.label,
            "domain": self.issue_spec.domain,
            "question": self.question,
            "facts": dict(self.facts),
            "fact_list": [
                {"id": fact_id, "label": FACTS[fact_id].label, "value": value} for fact_id, value in self.facts.items()
            ],
            "asked": list(self.asked),
            "rounds": self.rounds,
            "answered": self.answered,
            "wants": self.wants,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Case | None":
        """The case the screen sent back; None when it is not one this server made.
        It comes from the browser, so every field is checked rather than trusted."""
        if not isinstance(data, dict) or data.get("issue") not in ISSUES_BY_ID:
            return None
        question, facts, asked = data.get("question"), data.get("facts"), data.get("asked")
        # The question rides back from the browser inside the case: 200,000 letters there
        # reached the models where the same text as a message is refused (main.QueryRequest).
        if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION_CHARS:
            return None
        try:
            rounds = max(0, int(data.get("rounds") or 0))
        except (TypeError, ValueError):
            rounds = 0
        return cls(
            issue=data["issue"],
            question=question,
            facts=clean_facts(facts if isinstance(facts, dict) else {}),
            asked=[f for f in asked if isinstance(f, str) and f in FACTS] if isinstance(asked, list) else [],
            rounds=rounds,
            answered=data.get("answered") is True,
            wants=data.get("wants") if data.get("wants") in WANTS else None,
        )


def add_months(day: date, months: int) -> date:
    """The same day number months later, or the month's last day when it has none."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    for last in (day.day, 30, 29, 28):
        try:
            return date(year, month, min(day.day, last))
        except ValueError:
            continue
    raise ValueError(day)


# A deadline seemingly passed by at most this many days may have ended on a public
# holiday (설, 추석 and a weekend can run five days or more), which this code does not know.
HOLIDAY_SLACK_DAYS = 7


def last_filing_day(day: date) -> date:
    """The last day of a period, moved past a weekend: one that ends on a Saturday or a
    public holiday ends the next day (민법 제161조), and Sunday is a public holiday.
    Other public holidays are not known here; see HOLIDAY_SLACK_DAYS."""
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def remedy_deadline(dismissed: date, today: date) -> tuple[date, date, str]:
    """The 구제신청 deadline (근로기준법 제28조 제2항): the plain three months, the last
    filing day past a weekend, and "open", "maybe" (passed by a few days, so a public
    holiday may still keep it open) or "passed". Say the plain date, the safe day to aim
    for; decide "passed" by the moved one, so a weekend does not end the remedy early."""
    deadline = add_months(dismissed, 3)
    last = last_filing_day(deadline)
    over = (today - last).days
    return deadline, last, "open" if over <= 0 else "maybe" if over <= HOLIDAY_SLACK_DAYS else "passed"


def shown_deadline(deadline: date, last: date, today: date) -> str:
    """The date to file by: the plain three months, or the next weekday once those ended
    on a weekend that has not run out yet."""
    if deadline < today <= last:
        return f"{last.isoformat()}까지(해고일부터 3개월인 {deadline.isoformat()}이 주말이라 그다음 평일, 민법 제161조)"
    return f"{deadline.isoformat()}까지(해고일부터 3개월)"


def months_through(start: date, last: date) -> tuple[int, int]:
    """Whole months and days worked from start through last, the last day worked: that
    day counts, so 2025-01-01 through 2025-12-31 is twelve months, not eleven and thirty
    days. Counted to the last day instead, a person who worked exactly one year (every
    one-year contract) was told "1년 미만이라 퇴직금 대상이 아닙니다" beside a severance
    amount and a complaint draft that both took the year as full (2026-11-10)."""
    return _months_between(start, last + timedelta(days=1))


def _months_between(start: date, end: date) -> tuple[int, int]:
    """Whole months from start to end, and the days left over."""
    months = (end.year - start.year) * 12 + end.month - start.month
    if add_months(start, months) > end:
        months -= 1
    return months, (end - add_months(start, months)).days


def derived_lines(facts: dict[str, str], today: str | None = None) -> list[str]:
    """Periods and deadlines computed from the facts, so the answer model does not
    have to: given a start of 2026-06-01 and a dismissal on 2026-10-16 it once wrote
    "3개월 미만이라 예고 규정이 적용되지 않는다". Labelled as computed."""
    parse = lambda key: date.fromisoformat(facts[key]) if facts.get(key, UNKNOWN) != UNKNOWN else None
    start, dismissed, ended, contract_end = (parse(k) for k in ("start_date", "dismissal_date", "end_date", "contract_end"))
    now = date.fromisoformat(today) if today else date.today()
    lines = []
    last_day = dismissed or ended
    if start and last_day and last_day >= start:
        # To the day of notice as before; a day of leaving is the last day worked and counts.
        months, days = _months_between(start, last_day) if dismissed else months_through(start, last_day)
        marks = [
            "3개월 이상" if months >= 3 else "3개월 미만",
            "1년 이상" if months >= 12 else "1년 미만",
        ]
        lines.append(f"계속 근로 기간(계산): {months}개월 {days}일 ({', '.join(marks)})")
    # No remedy application in workplaces of four or fewer: given the deadline anyway,
    # the answer model told such a person to apply.
    if dismissed and facts.get("workplace_size") != "4명 이하":
        deadline, last, state = remedy_deadline(dismissed, now)
        if state == "passed":
            note = f" (오늘 {now.isoformat()} 기준 이미 지남)"
        elif state == "maybe":
            note = f" (오늘 {now.isoformat()} 기준 지났을 수 있음: 마지막 날이 공휴일이었다면 그다음 날까지, 민법 제161조)"
        elif deadline < now:
            note = f" (주말이라 {last.isoformat()}까지, 민법 제161조)"
        else:
            note = ""
        lines.append(f"부당해고 구제신청 기한(계산, 해고일부터 3개월): {deadline.isoformat()}까지{note}")
    if contract_end:
        lines.append(f"계약 종료(계산, 오늘 {now.isoformat()} 기준): {'이미 끝남' if contract_end < now else '아직 안 끝남'}")
    return lines


def question_dict(fact: Fact) -> dict[str, Any]:
    return {
        "id": fact.id,
        "label": fact.label,
        "question": fact.question,
        "why": fact.why,
        "kind": fact.kind,
        "options": list(fact.options),
    }


def next_step(case: Case, skip: bool = False) -> list[Fact]:
    """The facts to ask now; [] means answer. One round of at most MAX_QUESTIONS."""
    if skip or case.rounds >= 1:
        return []
    return case.missing()[:MAX_QUESTIONS]


def advance(
    message: str,
    case_data: dict[str, Any] | None,
    answers: dict[str, Any] | None,
    skip: bool,
    extract: Callable[[str, Issue], tuple[dict[str, str], str | None]],
    answer: Callable[[str, list[str], list[str]], dict[str, Any]],
    classify: Callable[[str], tuple[Issue | None, str | None]] | None = None,
    today: str | None = None,
    home: str | None = None,
) -> dict[str, Any]:
    """One turn of a case: take in what the person said, then ask or answer.

    extract(message, issue) reads facts from free text; answer(question, fact lines,
    articles) runs the usual retrieval, with the issue's articles, and answer;
    classify(message) names the issue when no keyword does; both also read what the
    person wants made (WANTS). home is the place the person set on screen, for the scope
    notice of a local question. Returns {"action": "ask" | "answer", "case": the case or
    None, "questions": [...] or "result": {...}, "plan": the diagnosis and steps
    (plan.py), "documents": drafts (documents.py) and "wants"}.
    """
    case = Case.from_dict(case_data)
    wants = None
    if case is None or case.answered:
        issue = detect_issue(message)
        # A follow-up in an answered case ("그럼 어디에 신청하나요?") keeps its case
        # rather than being read as a new one.
        if issue is None and case is None and classify is not None and message.strip():
            issue, wants = classify(message)
            if issue is not None and not _fits(issue, message):
                issue = None
        if issue is None:
            # Not one of the cases we ask about. A follow-up in an answered case is
            # still answered with that case's facts, unless it turns to a shop or office.
            if case is not None and _fits(case.issue_spec, message):
                # The draft asked for in the first message was brought forward then.
                case.wants = None
                return _answer_case(case, message, answer, today)
            articles = list(COMMERCIAL_LEASE_ARTICLES) if commercial_lease(message) else []
            return {
                "action": "answer", "case": None, "result": answer(message, [], articles),
                "scope": scope_notice(message, home), "wants": wants,
            }
        # A new issue in the same domain keeps what is already known about the person.
        inherited = case.facts if case is not None and case.issue_spec.domain == issue.domain else {}
        case = Case(issue=issue.id, question=message, facts=dict(inherited), wants=wants)
    if message.strip():
        facts, read_wants = extract(message, case.issue_spec)
        case.facts.update({k: v for k, v in facts.items() if k not in case.facts or v != UNKNOWN})
        case.wants = case.wants or read_wants
    # What the person picked on screen wins over what was read from their words.
    case.facts.update(clean_facts(answers or {}))
    ask = next_step(case, skip)
    if ask:
        case.asked.extend(fact.id for fact in ask)
        case.rounds += 1
        return {"action": "ask", "case": case.to_dict(), "questions": [question_dict(fact) for fact in ask]}
    case.answered = True
    return _answer_case(case, case.question, answer, today)


def _answer_case(case: Case, question: str, answer: Callable, today: str | None) -> dict[str, Any]:
    """Answer with the case's facts and the rules' diagnosis; the steps and document
    drafts go alongside."""
    from legal_agentic_rag.documents import make_documents
    from legal_agentic_rag.guide import guide
    from legal_agentic_rag.plan import make_plan

    plan = make_plan(case.issue, case.facts, case.question, today)
    articles = list(dict.fromkeys([*case.issue_spec.articles, *plan.articles]))
    return {
        "action": "answer",
        "case": case.to_dict(),
        "result": answer(question, case.fact_lines(today) + plan.fact_lines(), articles),
        "plan": plan.to_dict() if plan else None,
        "documents": [document.to_dict() for document in make_documents(case.issue, case.facts, today)],
        "guide": guide(case.issue),
        "wants": case.wants,
    }
