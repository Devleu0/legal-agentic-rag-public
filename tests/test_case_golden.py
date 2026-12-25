"""Everything the case flow works out in code, frozen, so moving that code changes nothing.

A characterization test (roadmap RF-3): it records what the code does now, right or
wrong, and fails on any difference. No model is called: the scenarios' facts are given
as the person would confirm them, the fake client (claude_fake.FakeClaude) stands in
for issue classification and fact extraction, and today is fixed.

Recorded: the issue tables and prompts, keyword detection, the facts asked next, the
rules' plan (diagnosis, steps, deadlines, amounts, agencies, pushback cards), the fact
lines given to the answer model, document drafts, follow-up questions, scope notices,
the "문서 만들기" forms, for every scenario in data/eval/case_scenarios.jsonl and for
grids of facts per issue (each fact known, "모르겠어요" or missing, and the boundaries:
workplace size, three months and one year of service, deadlines on and past weekends).

Large values are stored once under "blobs" and referred to by hash, which keeps the file
small; the comparison is still of the whole text. After an intended change, regenerate
with `python tests/test_case_golden.py` and review the diff.
"""

import difflib
import hashlib
import json
from datetime import date, timedelta
from itertools import product
from pathlib import Path

from claude_fake import FakeClaude
from legal_agentic_rag import case, documents, forms, guide, plan, pushback, scope
from legal_agentic_rag.calculators import calculate
from legal_agentic_rag.eval.scenarios import plan_text

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = Path(__file__).with_name("golden") / "case_outputs.json"
SCENARIOS = ROOT / "data" / "eval" / "case_scenarios.jsonl"
TODAY = "2026-10-17"  # the scenarios' today (eval.scenarios.TODAY), a Saturday
# A weekend and the Monday after: deadlines that end on a Saturday move to Monday.
TODAYS = (TODAY, "2026-10-18", "2026-10-19")
U = case.UNKNOWN


def _day(text: str, days: int) -> str:
    return (date.fromisoformat(text) + timedelta(days=days)).isoformat()


class Recorder:
    """Values by hash, nested ones first, so a step, an agency or a draft shared by many
    cases is written once. A value replaced by its hash reads "#" and twelve hex digits."""

    SHORT = 80  # JSON characters; shorter values stay where they are

    def __init__(self):
        self.blobs: dict[str, object] = {}

    def __call__(self, value: object) -> object:
        if isinstance(value, dict):
            value = {key: self(item) for key, item in value.items()}
        elif isinstance(value, (list, tuple)):
            value = [self(item) for item in value]
        text = json.dumps(value, ensure_ascii=False)
        if len(text) < self.SHORT:
            return value
        key = "#" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        self.blobs.setdefault(key, value)
        return key


def _answer_recorder():
    calls = []

    def answer(question, facts, articles):
        calls.append({"question": question, "facts": list(facts), "articles": list(articles)})
        return {"status": "ANSWERED", "answer": "답"}

    return answer, calls


# --- tables and prompts -------------------------------------------------------------


def tables() -> dict:
    extract_systems = {}
    for issue in case.ISSUES:
        client = FakeClaude(other="{}")
        case.extract_facts("질문", issue, client, "model", today=TODAY)
        extract_systems[issue.id] = client.calls[0]["system"]
    classify_client = FakeClaude(other='{"issue": null}')
    case.classify_issue("질문", classify_client, "model")
    return {
        "types": {
            "ISSUES": type(case.ISSUES).__name__,
            "ISSUES_BY_ID": type(case.ISSUES_BY_ID).__name__,
            "RULES": type(plan.RULES).__name__,
            "FOLLOW_UPS": type(guide.FOLLOW_UPS).__name__,
            "FOLLOW_UPS values": sorted({type(v).__name__ for v in guide.FOLLOW_UPS.values()}),
            "PUSHBACKS": type(pushback.PUSHBACKS).__name__,
        },
        "issues": [repr(issue) for issue in case.ISSUES],
        "issues_by_id": {key: repr(issue) for key, issue in case.ISSUES_BY_ID.items()},
        "issues_by_id_same_objects": all(case.ISSUES_BY_ID[i.id] is i for i in case.ISSUES),
        "facts": [repr(fact) for fact in case.FACTS.values()],
        "fact_ids": list(case.FACTS),
        "rules": sorted(plan.RULES),
        "follow_ups": {key: list(value) for key, value in guide.FOLLOW_UPS.items()},
        "pushbacks": list(pushback.PUSHBACKS),
        "classify_prompt": case.CLASSIFY_PROMPT,
        "classify_system": classify_client.calls[0]["system"],
        "extract_prompt": case.EXTRACT_PROMPT,
        "extract_systems": extract_systems,
        "commercial_lease_articles": list(case.COMMERCIAL_LEASE_ARTICLES),
        "max_questions": case.MAX_QUESTIONS,
        "templates": [template.to_dict() for template in forms.TEMPLATES],
        "template_ids": list(forms.TEMPLATES_BY_ID),
    }


# --- keyword detection --------------------------------------------------------------

TRICKY = (
    "가게 보증금을 못 돌려받았어요",
    "상가 계약 갱신 거절당했어요",
    "사무실 임대차 계약 갱신을 거절당했어요",
    "가게 사장님이 내일부터 나오지 말래요",
    "부동산 사무실에서 보증금을 안 돌려준대요",
    "전세보증금 반환보증 보증료를 지원받으려면 어떻게 하나요?",
    "보증료 지원을 받으려는데 집주인이 보증금을 못 돌려준대요",
    "길고양이에게 밥을 주면 과태료가 얼마인가요?",
    "과태료가 나왔는데 얼마 내야 해요?",
    "과태료 고지서를 받았는데 억울해요",
    "대출금을 못 갚으면 어떻게 되나요?",
    "친구한테 빌려줬는데 대출 받아서 갚겠다더니 연락이 없어요",
    "친구가 저한테 진 빚을 안 갚아요",
    "재산세 고지서가 나왔는데 과태료도 붙었어요",
    "신호위반 딱지를 받았어요",
    "신호위반 과태료 딱지를 받았어요",
    "주정차 위반 과태료 고지서를 받았어요",
    "관리비 고지서에 과태료가 있어요",
    "회사에서 나가라는데 계약직이에요",
    "사장님이 내일부터 나가라고 했어요",
    "집주인이 계약 끝나면 나가라고 했어요",
    "운전면허 갱신은 어떻게 하나요?",
    "비자 갱신이 거절됐어요",
    "친구한테 빌려준 돈을 못 돌려받고 있어요",
    "퇴직금도 못 받고 월급도 밀렸어요",
    "해고당했는데 퇴직금은요?",
    "카페를 5년째 운영 중인데 건물주가 재계약을 안 해준대요",
    "식당에서 2년 일했는데 그만 나오래요",
    "상가주택 2층 원룸 보증금을 못 받았어요",
    "1층이 가게인 빌라에 사는데 전세금을 못 받았어요",
    "집주인이 보증금 반환을 거부해요. 전세 지원 대상인가요?",
    "영업정지 처분을 받았는데 행정심판을 하고 싶어요",
    "과징금이 부과됐어요",
    "고의로 남에게 손해를 끼치면 어떤 책임을 지나요?",
    "",
    "   ",
)


def detection(scenarios: list[dict]) -> dict:
    messages = [row["message"] for row in scenarios]
    messages += [question for questions in guide.FOLLOW_UPS.values() for question in questions]
    for issue in case.ISSUES:
        for keyword in issue.keywords:
            messages += [keyword, f"집주인이 {keyword} 문제로 연락이 없어요", f"회사에서 {keyword} 문제가 생겼어요"]
    messages += TRICKY
    found = case.detect_issue
    return {message: (found(message).id if found(message) else None) for message in dict.fromkeys(messages)}


# --- whole turns ----------------------------------------------------------------------


def scenario_flows(scenarios: list[dict], blob: Recorder) -> dict:
    """Each scenario three ways: facts asked and answered ("모르겠어요" for those the
    scenario leaves out), all facts read from the first message, or skipped. The model's
    classification is taken to be the scenario's issue. Then follow-ups in the answered case."""
    flows = {}
    for row, mode in product(scenarios, ("ask", "told", "skip")):
        answer, calls = _answer_recorder()
        known = row["user_facts"]

        def extract(message, issue, mode=mode, known=known):
            return ({k: v for k, v in known.items() if k in issue.facts} if mode == "told" else {}), None

        classify = lambda message, issue_id=row.get("issue"): (case.ISSUES_BY_ID.get(issue_id), None)
        step = lambda message, data, replies, skip=False: case.advance(
            message, data, replies, skip, extract=extract, answer=answer, classify=classify, today=TODAY
        )
        turns = [step(row["message"], None, None, mode == "skip")]
        if turns[-1]["action"] == "ask":
            replies = {question["id"]: known.get(question["id"], U) for question in turns[-1]["questions"]}
            turns.append(step("", turns[-1]["case"], replies))
        if mode == "ask" and turns[-1].get("case"):
            answered = turns[-1]["case"]
            for follow_up in ("그럼 어디에 물어보면 되나요?", "가게 보증금은요?", "퇴직금도 못 받았어요"):
                turns.append(step(follow_up, answered, None))
        flows[f"{row['id']}|{mode}"] = blob({
            "turns": turns,
            "plan_text": [plan_text(turn.get("plan") or {}) for turn in turns],
            "answer_calls": calls,
        })
    return flows


OUT_OF_SCOPE = (
    "옆집 사람이 제 차를 긁고 도망갔는데 감옥 보낼 수 있나요?",
    "전세사기 피해자로 인정받으면 어떤 지원을 받나요?",
    "전세사기 집주인을 고소하고 싶어요",
    "가게 보증금을 못 돌려받았어요",
    "상가 계약 갱신 거절당했어요",
    "광주 북구 청년 월세 지원금은 얼마인가요?",
    "우리 동네 출산 지원금 알려주세요",
    "청년 지원금 받으려면 어떻게 하나요?",
    "고의로 남에게 손해를 끼치면 어떤 책임을 지나요?",
    "이혼하면 재산분할은 어떻게 하나요?",
    "점장이 이번 주까지만 나오라고 했어요",
)


def scope_flows(blob: Recorder) -> dict:
    """Messages no keyword places: the model reads no issue, or one that does not fit."""
    flows = {}
    for message, home, model_says in product(OUT_OF_SCOPE, (None, "광주광역시 북구"), (None, "deposit_return", "dismissal")):
        answer, calls = _answer_recorder()
        turn = case.advance(
            message, None, None, False,
            extract=lambda m, i: ({}, None), answer=answer,
            classify=lambda m, issue_id=model_says: (case.ISSUES_BY_ID.get(issue_id), None),
            today=TODAY, home=home,
        )
        flows[f"{message}|{home}|{model_says}"] = blob({"turn": turn, "answer_calls": calls})
        flows[f"{message}|{home}|notice"] = blob(scope.scope_notice(message, home))
    return flows


def inherited_flows(blob: Recorder) -> dict:
    """A new issue in the same domain keeps the facts already known; another domain does not."""
    flows = {}
    starts = {
        "dismissal": {"workplace_size": "5명 이상", "start_date": "2024-03-04", "dismissal_date": "2026-10-16"},
        "deposit_return": {"contract_end": "2026-09-30", "deposit": "200000000"},
        "money_claim": {"due_date": "2026-03-31", "claim_amount": "5000000"},
    }
    for (issue_id, facts), message in product(
        starts.items(), ("퇴직금도 못 받았어요", "집주인이 계약 갱신을 거절했어요", "과태료 고지서를 받았어요", "월급이 밀렸어요")
    ):
        answer, calls = _answer_recorder()
        data = {"issue": issue_id, "question": "처음 질문", "facts": facts, "asked": [], "rounds": 1, "answered": True}
        turn = case.advance(message, data, None, False, extract=lambda m, i: ({}, None), answer=answer, today=TODAY)
        flows[f"{issue_id}|{message}"] = blob({"turn": turn, "answer_calls": calls})
    return flows


# --- facts grids per issue -------------------------------------------------------------


def _facts(ids: tuple[str, ...], values: tuple) -> dict[str, str]:
    return {fact_id: value for fact_id, value in zip(ids, values) if value is not None}


def grids() -> list[tuple[str, dict, str, str]]:
    """(issue, facts, message, today) to run the rules, drafts and questions on."""
    cases = []
    add = lambda issue, facts, message="", today=TODAY: cases.append((issue, facts, message, today))
    sizes = ("5명 이상", "4명 이하", U, None)
    yes_no = ("네", "아니요", U, None)

    # 해고: tenure around three months, the remedy deadline open, on a weekend, a few days
    # past (a holiday may keep it open) and long past; the written notice; the wage.
    tenures = (
        ("2026-06-01", "2026-10-16"), ("2026-07-16", "2026-10-16"), ("2026-07-17", "2026-10-16"),
        (U, "2026-10-16"), (None, None), ("2024-03-04", "2026-05-29"), ("2023-09-01", "2026-11-30"),
        ("2026-11-01", "2026-10-16"), (U, U), ("2025-05-12", None), (None, "2026-07-12"),
    )
    ids = ("workplace_size", "start_date", "dismissal_date", "written_notice")
    for size, (start, dismissed), notice in product(sizes, tenures, yes_no):
        add("dismissal", _facts(ids, (size, start, dismissed, notice)))
    for size, (start, dismissed), wage in product(sizes, tenures[:3] + tenures[5:6], ("2090000", U, None)):
        add("dismissal", _facts(ids + ("monthly_wage",), (size, start, dismissed, "아니요", wage)))
    # Dismissed on these days, the three months end around TODAYS: open, on a weekend,
    # a few days past (a holiday may keep them open) or long past.
    sweep = [_day("2026-07-04", offset) for offset in range(21)]
    for size, dismissed, today in product(("5명 이상", None), sweep, TODAYS):
        add("dismissal", _facts(ids, (size, "2025-01-01", dismissed, None)), "", today)
    messages = ("수습 기간이라며 나가래요", "회사가 경영이 어렵다며 구조조정한대요", "문자로 해고 통보를 받았어요", "카톡으로 그만 나오래요", "정리해고래요")
    for size, notice, message in product(sizes, ("아니요", None), messages):
        add("dismissal", _facts(ids, (size, "2026-06-01", "2026-10-16", notice)), message)

    # 임금 체불: employed or not, amounts around the small-claim limit, workplace size,
    # and dates carried over from another labor case.
    ids = ("still_employed", "unpaid_amount", "workplace_size")
    for employed, amount, size in product(yes_no, ("2500000", "30000000", "30000001", U, None), sizes):
        add("unpaid_wages", _facts(ids, (employed, amount, size)))
    for employed, extra in product(yes_no, ({"start_date": "2025-03-02", "end_date": "2026-09-30"}, {"end_date": U})):
        add("unpaid_wages", {**_facts(ids, (employed, "2500000", "5명 이상")), **extra})

    # 퇴직금: one year exactly, a day short, a leap year, 14 days after leaving, hours, wage.
    spans = (
        ("2025-09-01", "2026-09-30"), ("2025-01-01", "2025-12-31"), ("2025-01-02", "2025-12-31"),
        ("2024-01-01", "2024-12-30"), ("2023-03-01", "2024-02-29"), ("2025-10-10", "2026-10-09"),
        ("2023-07-03", "2026-10-03"), ("2023-07-03", "2026-10-02"), (U, "2026-09-30"), ("2025-01-01", U),
        (None, None), ("2026-09-30", "2025-09-01"), ("2023-07-03", None),
    )
    ids = ("start_date", "end_date", "weekly_hours", "monthly_wage")
    for (start, end), hours, wage in product(spans, ("15시간 이상", "15시간 미만", U, None), ("2500000", U, None)):
        add("severance", _facts(ids, (start, end, hours, wage)))
    for wage in ("1", "100000000", "9999999999"):
        add("severance", _facts(ids, ("2023-07-03", "2026-09-15", "15시간 이상", wage)))

    # 보증금: ended, ends today, two months' notice still open, on its last day or passed.
    ends = ("2026-09-30", "2026-10-17", "2027-02-28", "2026-11-30", "2026-12-17", "2026-12-18", U, None)
    ids = ("contract_end", "moved_out", "registered", "deposit")
    for end, moved, registered in product(ends, yes_no, yes_no):
        add("deposit_return", _facts(ids, (end, moved, registered, "200000000")))
    for end, deposit in product(("2026-09-30", "2027-02-28"), ("30000000", "30000001", U, None)):
        add("deposit_return", _facts(ids, (end, "아니요", "네", deposit)))
    said = (
        "집주인이 집을 팔았대요", "청소비랑 도배비를 빼고 준대요", "집이 경매로 넘어간대요", "전세보증보험에 들었어요",
        "묵시적으로 갱신됐는데 중간에 나가고 싶어요", "집이 팔렸고 경매도 들어갔고 보증보험도 있어요",
    )
    for end, message in product(("2026-09-30", "2027-02-28", None), said):
        add("deposit_return", _facts(ids, (end, "아니요", "네", "200000000")), message)

    # 계약 갱신: the window from six to two months before the end, on its last day, passed,
    # not open yet, month ends, ended; the landlord moving in or saying nothing.
    ends = (None, U, "2026-07-31", "2026-10-17", "2027-03-31", "2026-12-17", "2026-12-18", "2026-11-30",
            "2027-08-31", "2027-04-30", "2027-02-28")
    ids = ("contract_end", "renewal_used")
    for end, used in product(ends, yes_no):
        add("renewal", _facts(ids, (end, used)))
    said = ("집주인이 실거주한대요", "집주인이 직접 들어와 산대요", "다른 세입자를 들였어요", "그냥 계속 살고 있어요",
            "집주인이 아무 말이 없었어요", "집을 판대요")
    for end, message in product(("2026-07-31", "2027-03-31", None), said):
        add("renewal", _facts(ids, (end, "아니요")), message)

    # 빌려준 돈: due in the future, today, past; the ten-year limit to the day.
    dues = (None, U, "2026-12-31", "2026-10-17", "2026-03-31", "2016-10-17", "2016-10-16", "2015-01-01")
    ids = ("due_date", "claim_amount", "has_proof")
    for due, proof in product(dues, yes_no):
        add("money_claim", _facts(ids, (due, "5000000", proof)))
    for amount in ("30000000", "30000001", U, None):
        add("money_claim", _facts(ids, ("2026-03-31", amount, "네")))

    # 과태료·처분: 30, 60 and 90 days from the notice, on and past weekends; the issuer.
    ids = ("disposition_kind", "notice_date", "issuer")
    kinds = ("과태료", "그 밖의 처분", U, None)
    notices = [_day(TODAY, -days) for days in (0, 29, 30, 31, 33, 37, 38, 45, 59, 60, 61, 63, 67, 68, 89, 90, 91, 95, 98, 100, 200)]
    for kind, notice, today in product(("과태료", "그 밖의 처분", None), notices + [U, None], TODAYS):
        add("disposition", _facts(ids, (kind, notice, "시·군·구청")), "", today)
    for kind, issuer in product(kinds, ("시·군·구청", "그 밖의 기관", U, None)):
        add("disposition", _facts(ids, (kind, "2026-10-15", issuer)))
    for kind, message in product((U, None), ("과태료 고지서를 받았어요", "주정차 위반 딱지를 받았어요", "영업정지 처분을 받았어요")):
        add("disposition", _facts(ids, (kind, "2026-10-01", "시·군·구청")), message)
    return cases


def grid_outputs(blob: Recorder) -> dict:
    outputs = {}
    for issue_id, facts, message, today in grids():
        made = plan.make_plan(issue_id, facts, message, today)
        held = case.Case(issue=issue_id, question=message or "질문", facts=dict(facts))
        key = f"{issue_id}|{json.dumps(facts, ensure_ascii=False)}|{message}|{today}"
        # The case's own fact lines end with case.derived_lines; the plan's text is
        # recorded with the scenarios (eval.scenarios.plan_text).
        outputs[key] = {
            "missing": [fact.id for fact in held.missing()],
            "ask": blob([case.question_dict(fact) for fact in case.next_step(held)]),
            "case_fact_lines": blob(held.fact_lines(today)),
            "plan": blob(made.to_dict()),
            "plan_fact_lines": blob(made.fact_lines()),
            "plan_bool": bool(made),
            "documents": blob([document.to_dict() for document in documents.make_documents(issue_id, facts, today)]),
        }
    return outputs


# --- the rest: guide, forms, models faked, calculators ----------------------------------


def others() -> dict:
    classified = {}
    for reply in [f'{{"issue": "{issue.id}"}}' for issue in case.ISSUES] + ['{"issue": null}', '{"issue": "x"}', "[]", "not json"]:
        found, wants = case.classify_issue("질문", FakeClaude(other=reply), "model")
        classified[reply] = found.id if found else None
    extract_reply = json.dumps({"facts": {
        "start_date": {"value": "2026-07-01", "quote": "7월 1일에 입사"},
        "dismissal_date": {"value": "2025-10-16", "quote": "어제 문자로 해고"},
        "workplace_size": {"value": "5명 이상", "quote": "직원은 5명 이상"},
        "written_notice": {"value": "아니요", "quote": "없는 말"},
        "monthly_wage": {"value": "모르겠어요", "quote": "월급은"},
    }}, ensure_ascii=False)
    extracted = {
        issue.id: case.extract_facts(
            "7월 1일에 입사했는데 어제 문자로 해고됐어요. 직원은 5명 이상이에요. 월급은 모르겠어요",
            issue, FakeClaude(other=extract_reply), "model", today=TODAY,
        )[0]
        for issue in case.ISSUES
    }
    rule_lines = plan.make_plan("dismissal", {"workplace_size": "4명 이하"}, "", TODAY).fact_lines()
    check_client = FakeClaude(other='{"contradicted": [1, 2, 99]}')
    contradicted = plan.contradicted_rules("답변", rule_lines, check_client, "model")
    filled = {
        "contract_end": "2026-09-30", "deposit": "200000000", "workplace_size": "5명 이상", "start_date": "2025-03-02",
        "dismissal_date": "2026-10-16", "written_notice": "아니요", "monthly_wage": "2090000", "still_employed": "아니요",
        "unpaid_amount": "2500000", "end_date": "2026-09-30", "claim_amount": "5000000", "due_date": "2026-03-31",
        "notice_date": "2026-10-15", "crime_kind": "사기", "incident_date": "2026-10-01", "incident_place": "중고거래 앱",
        "damage_amount": "300000", "story": "물건값을 받고 연락을 끊었어요",
    }
    drafts = {}
    for template in forms.TEMPLATES:
        for label, values in (("filled", filled), ("empty", {}), ("future", {**filled, "contract_end": "2027-02-28"})):
            drafts[f"{template.id}|{label}"] = forms.draft(template.id, values, today=TODAY).to_dict()
    errors = {}
    for template_id, values in (
        ("deposit_letter", {"contract_end": "2026/10/01"}), ("deposit_letter", {"deposit": "1억"}),
        ("remedy_application", {"workplace_size": "100명"}), ("criminal_complaint", {"story": "가" * 2001}),
        ("remedy_application", {"written_notice": "모르겠어요"}),
    ):
        try:
            forms.draft(template_id, values, today=TODAY)
            errors[f"{template_id}|{values}"] = None
        except ValueError as error:
            errors[f"{template_id}|{json.dumps(values, ensure_ascii=False)[:60]}"] = str(error)
    amounts = {}
    for args in (("notice_pay", 2090000), ("severance", 2500000, "2025-01-01", "2025-12-31"),
                 ("severance", 2500000, "2025-01-02", "2025-12-31"), ("severance", 0, "2025-01-01", "2026-01-01")):
        amount = calculate(*args)
        amounts[repr(args)] = amount.to_dict() if amount else None
    return {
        "guide": {str(issue_id): guide.guide(issue_id) for issue_id in [*guide.FOLLOW_UPS, None, "unknown"]},
        "classify": classified,
        "extract": extracted,
        "contradicted": {"rules": rule_lines, "found": contradicted, "system": check_client.calls[0]["system"]},
        "drafts": drafts,
        "form_errors": errors,
        "amounts": amounts,
        "unknown_issue": {
            "plan": plan.make_plan("no_such_issue", {}, "", TODAY).to_dict(),
            "documents": documents.make_documents("no_such_issue", {}, TODAY),
        },
    }


def snapshot() -> dict:
    scenarios = [json.loads(line) for line in SCENARIOS.read_text(encoding="utf-8").splitlines() if line.strip()]
    blob = Recorder()
    result = {
        "tables": tables(),
        "detect": detection(scenarios),
        "scenarios": scenario_flows(scenarios, blob),
        "out_of_scope": scope_flows(blob),
        "inherited": inherited_flows(blob),
        "grids": grid_outputs(blob),
        "others": {key: blob(value) for key, value in others().items()},
    }
    result["blobs"] = blob.blobs
    return result


def render(data: dict) -> str:
    """JSON with one entry of each section per line, so a change shows as a few lines."""
    lines = ["{"]
    for number, (name, section) in enumerate(data.items(), start=1):
        lines.append(f" {json.dumps(name)}: {{")
        for count, (key, value) in enumerate(section.items(), start=1):
            comma = "," if count < len(section) else ""
            lines.append(f"  {json.dumps(key, ensure_ascii=False)}: {json.dumps(value, ensure_ascii=False)}{comma}")
        lines.append(" }" + ("," if number < len(data) else ""))
    lines.append("}")
    return "\n".join(lines) + "\n"


def _differences(expected: dict, actual: dict, limit: int = 5) -> list[str]:
    """The first cases that differ, with their values (blobs resolved) diffed line by line."""
    found = []
    for section in dict.fromkeys([*expected, *actual]):
        if section == "blobs":
            continue
        old, new = expected.get(section, {}), actual.get(section, {})
        for key in dict.fromkeys([*old, *new]):
            if old.get(key) == new.get(key):
                continue
            before = json.dumps(_expand(old.get(key), expected["blobs"]), ensure_ascii=False, indent=1).splitlines()
            after = json.dumps(_expand(new.get(key), actual["blobs"]), ensure_ascii=False, indent=1).splitlines()
            diff = "\n".join(list(difflib.unified_diff(before, after, "golden", "now", lineterm="", n=2))[:60])
            found.append(f"[{section}] {key}\n{diff}")
            if len(found) >= limit:
                return found
    return found


def _expand(value, blobs):
    """The value with every hash replaced by what it stands for."""
    if isinstance(value, str) and value in blobs:
        return _expand(blobs[value], blobs)
    if isinstance(value, dict):
        return {key: _expand(item, blobs) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand(item, blobs) for item in value]
    return value


def test_the_case_flow_computes_what_it_did():
    expected_text = GOLDEN.read_text(encoding="utf-8")
    actual = snapshot()
    actual_text = render(actual)
    if actual_text != expected_text:
        details = _differences(json.loads(expected_text), json.loads(actual_text)) or ["(only the order or the blobs differ)"]
        raise AssertionError("case outputs differ from tests/golden/case_outputs.json:\n\n" + "\n\n".join(details))


def test_the_grids_cover_every_issue_and_fact():
    covered = {issue for issue, *_ in grids()}
    assert covered == {issue.id for issue in case.ISSUES}
    for issue in case.ISSUES:
        seen = [facts for issue_id, facts, *_ in grids() if issue_id == issue.id]
        for fact_id in issue.facts:
            assert any(facts.get(fact_id) == U for facts in seen), (issue.id, fact_id)
            assert any(fact_id not in facts for facts in seen), (issue.id, fact_id)
            assert any(facts.get(fact_id) not in (None, U) for facts in seen), (issue.id, fact_id)


if __name__ == "__main__":
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(render(snapshot()), encoding="utf-8", newline="\n")
    print(f"wrote {GOLDEN.relative_to(ROOT)}")
