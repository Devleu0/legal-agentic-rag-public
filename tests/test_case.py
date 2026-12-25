from datetime import date
from types import SimpleNamespace

from legal_agentic_rag.case import FACTS, ISSUES_BY_ID, Case, advance, detect_issue, extract_facts, normalize_value
from legal_agentic_rag.guide import FOLLOW_UPS
from claude_fake import FakeClaude


def _answer_recorder():
    calls = []

    def answer(question, facts, articles=()):
        calls.append((question, facts))
        return {"status": "ANSWERED", "answer": "답"}

    return answer, calls


def test_issues_are_recognized_from_everyday_words():
    assert detect_issue("사장님이 문자로 내일부터 나오지 말래요").id == "dismissal"
    assert detect_issue("계약이 끝났는데 집주인이 보증금을 안 돌려줘요").id == "deposit_return"
    assert detect_issue("퇴직금은 얼마나 일해야 받나요?").id == "severance"
    assert detect_issue("집주인이 계약 갱신을 거절했어요").id == "renewal"
    assert detect_issue("고의로 남에게 손해를 끼치면 어떤 책임을 지나요?") is None


def test_a_shop_or_office_lease_is_not_taken_as_a_home_lease():
    # 상가건물 임대차보호법 applies there, so the 전월세 issues and their articles do not.
    assert detect_issue("가게 보증금을 못 돌려받았어요") is None
    assert detect_issue("상가 계약 갱신 거절당했어요") is None
    assert detect_issue("사무실 임대차 계약 갱신을 거절당했어요") is None
    # A shop is still a workplace, and a realtor's office still lets homes.
    assert detect_issue("가게 사장님이 내일부터 나오지 말래요").id == "dismissal"
    assert detect_issue("부동산 사무실에서 보증금을 안 돌려준대요").id == "deposit_return"


def test_values_are_stored_in_one_form_per_kind():
    assert normalize_value(FACTS["start_date"], "2026년 7월 1일") == "2026-07-01"
    assert normalize_value(FACTS["start_date"], "2026-02-30") is None
    assert normalize_value(FACTS["deposit"], "3억 2천만원") == "320000000"
    assert normalize_value(FACTS["deposit"], "1,200,000원") == "1200000"
    assert normalize_value(FACTS["moved_out"], "아니요") == "아니요"
    assert normalize_value(FACTS["workplace_size"], "5명 이상") == "5명 이상"
    assert normalize_value(FACTS["workplace_size"], "열 명") is None
    assert normalize_value(FACTS["moved_out"], "모르겠어요") == "모르겠어요"


def test_a_new_case_asks_once_for_the_facts_its_issue_turns_on():
    answer, calls = _answer_recorder()
    turn = advance(
        "사장님이 문자로 내일부터 나오지 말래요. 일한 지 3개월쯤 됐어요.",
        None, None, False,
        extract=lambda message, issue: ({"dismissal_date": "2026-10-16"}, None),
        answer=answer,
    )
    assert turn["action"] == "ask"
    # Already told: dismissal date. Asked: the three most decisive of the rest.
    assert [q["id"] for q in turn["questions"]] == ["workplace_size", "start_date", "written_notice"]
    assert all(q["why"] for q in turn["questions"])
    assert calls == []

    reply = advance(
        "", turn["case"], {"workplace_size": "5명 이상", "start_date": "2026-07-01", "written_notice": "아니요"}, False,
        extract=lambda message, issue: ({}, None), answer=answer,
    )
    assert reply["action"] == "answer" and reply["case"]["answered"]
    question, facts = calls[0]
    assert question.startswith("사장님이 문자로")  # retrieval searches the first message
    rules = [line for line in facts if line.startswith("판단(규칙): ")]
    computed = [line for line in facts if line.startswith(("할 일 기한(계산)", "금액(계산)"))]
    assert computed == ["할 일 기한(계산): 사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요 — 2027-01-16까지(해고일부터 3개월)"]
    assert any("근속 기간과 관계없이" in line for line in rules)  # 제27조 is not tied to tenure
    assert reply["plan"]["steps"][0]["deadline"] == "2027-01-16까지(해고일부터 3개월)"
    assert [line for line in facts if line not in rules + computed] == [
        "사업장 인원: 5명 이상",
        "입사일: 2026-07-01",
        "해고 통보일: 2026-10-16",
        "서면 통지: 아니요",
        # Worked out in code, not left to the answer model.
        "계속 근로 기간(계산): 3개월 15일 (3개월 이상, 1년 미만)",
        "부당해고 구제신청 기한(계산, 해고일부터 3개월): 2027-01-16까지",
    ]


def test_periods_and_deadlines_are_computed_from_the_facts():
    from legal_agentic_rag.case import add_months, derived_lines

    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert derived_lines({"start_date": "2026-07-20", "dismissal_date": "2026-10-16"})[0] == (
        "계속 근로 기간(계산): 2개월 26일 (3개월 미만, 1년 미만)"
    )
    assert derived_lines({"contract_end": "2026-09-30"}, today="2026-10-17") == [
        "계약 종료(계산, 오늘 2026-10-17 기준): 이미 끝남"
    ]
    assert derived_lines({"workplace_size": "4명 이하", "dismissal_date": "2026-10-16"}) == []
    assert derived_lines({"start_date": "모르겠어요", "dismissal_date": "2026-10-16"}) == [
        "부당해고 구제신청 기한(계산, 해고일부터 3개월): 2027-01-16까지"
    ]


def test_skipping_answers_with_what_is_known():
    answer, calls = _answer_recorder()
    turn = advance("보증금을 안 돌려줘요", None, None, False, extract=lambda m, i: ({}, None), answer=answer)
    reply = advance("", turn["case"], None, True, extract=lambda m, i: ({}, None), answer=answer)
    assert reply["action"] == "answer" and calls[0][0] == "보증금을 안 돌려줘요"
    # A demand letter comes with the answer, its blanks left for the person.
    assert [d["id"] for d in reply["documents"]] == ["deposit_letter", "lease_registration"]
    assert "[보증금 금액]" in reply["documents"][0]["blanks"]


def test_questions_outside_the_known_issues_are_answered_directly():
    answer, calls = _answer_recorder()
    turn = advance("고의로 남에게 손해를 끼치면 어떤 책임을 지나요?", None, None, False, extract=lambda m, i: ({}, None), answer=answer)
    assert turn["action"] == "answer" and turn["case"] is None and turn["result"] == {"status": "ANSWERED", "answer": "답"}
    # The person is told where the service stops, and a criminal matter points to the police.
    assert turn["scope"]["area"] == "other"
    crime = advance("옆집 사람이 제 차를 긁고 도망갔는데 감옥 보낼 수 있나요?", None, None, False, extract=lambda m, i: ({}, None), answer=answer)
    assert crime["scope"]["area"] == "criminal" and [a["id"] for a in crime["scope"]["agencies"]] == ["police", "klac"]


def test_a_shop_lease_is_answered_with_the_commercial_lease_act():
    calls = []

    def record(question, facts, articles):
        calls.append(articles)
        return {"status": "ANSWERED", "answer": "답"}

    # A model that still reads a home lease into it is overruled.
    turn = advance(
        "가게 보증금을 못 돌려받았어요", None, None, False,
        extract=lambda m, i: ({}, None), answer=record, classify=lambda m: (ISSUES_BY_ID["deposit_return"], None),
    )
    assert turn["action"] == "answer" and turn["case"] is None and "plan" not in turn
    assert turn["scope"]["area"] == "commercial_lease" and "상가건물 임대차보호법" in turn["scope"]["text"]
    assert calls[0] and all(article.startswith("상가건물 임대차보호법") for article in calls[0])
    # A follow-up about a shop after a home case is not answered with the home's facts.
    home = advance(
        "집주인이 계약 갱신을 거절했어요", None, None, True, extract=lambda m, i: ({}, None), answer=record
    )
    shop = advance("제 가게 계약 갱신도 같나요?", home["case"], None, False, extract=lambda m, i: ({}, None), answer=record)
    assert shop["case"] is None and shop["scope"]["area"] == "commercial_lease"


def test_a_follow_up_keeps_the_facts_of_the_case():
    answer, calls = _answer_recorder()
    case = {"issue": "dismissal", "question": "해고됐어요", "facts": {"workplace_size": "5명 이상"}, "rounds": 1, "answered": True}
    advance("그럼 어디에 신청하나요?", case, None, False, extract=lambda m, i: ({}, None), answer=answer,
            classify=lambda m: (_ for _ in ()).throw(AssertionError("a follow-up is not classified")))
    assert calls[0][0] == "그럼 어디에 신청하나요?" and calls[0][1][0] == "사업장 인원: 5명 이상"
    # A follow-up the screen offers is answered in the case too, and offers its own.
    offered = advance(FOLLOW_UPS["dismissal"][0], case, None, False, extract=lambda m, i: ({}, None), answer=answer)
    assert offered["case"]["issue"] == "dismissal" and calls[-1][1][0] == "사업장 인원: 5명 이상"
    assert offered["guide"]["follow_ups"] == list(FOLLOW_UPS["dismissal"])
    # A new issue in the same domain starts a new case but keeps what is known.
    turn = advance("퇴직금도 받을 수 있나요?", case, None, False, extract=lambda m, i: ({}, None), answer=answer)
    assert turn["case"]["issue"] == "severance" and turn["case"]["facts"] == {"workplace_size": "5명 이상"}


def _client(reply):
    return FakeClaude(other=reply)


def test_extraction_keeps_only_valid_facts_of_the_issue():
    reply = (
        '{"facts": {"start_date": {"value": "2026-07-01", "quote": "7월 1일에 입사"}, "deposit": "1억", '
        '"workplace_size": {"value": "열 명", "quote": "입사"}, "written_notice": {"value": "아니요", "quote": "문자로"}, '
        '"dismissal_date": "2026-10-16"}}'
    )
    client = _client(reply)
    facts = extract_facts("7월 1일에 입사했는데 문자로 해고됐어요", ISSUES_BY_ID["dismissal"], client, "model", today="2026-10-17")[0]
    # deposit is not a dismissal fact; "열 명" is not one of the options; a fact
    # without the words it was read from is dropped.
    assert facts == {"start_date": "2026-07-01", "written_notice": "아니요"}


def test_the_answer_searches_the_articles_the_issue_is_decided_by():
    seen = []
    advance(
        "해고됐어요", None, None, True,
        extract=lambda m, i: ({}, None),
        answer=lambda question, facts, articles: seen.append(articles) or {"status": "ANSWERED"},
    )
    assert seen == [["근로기준법 제23조", "근로기준법 제26조", "근로기준법 제27조", "근로기준법 제28조"]]


def test_unknown_read_from_free_text_does_not_stop_the_question():
    reply = (
        '{"facts": {"workplace_size": {"value": "모르겠어요", "quote": "해고"}, '
        '"dismissal_date": {"value": "2026-10-16", "quote": "어제"}}}'
    )
    assert extract_facts("어제 해고됐어요", ISSUES_BY_ID["dismissal"], _client(reply), "model")[0] == {"dismissal_date": "2026-10-16"}


def test_a_date_is_taken_only_from_words_that_name_a_day():
    # "3개월쯤" is not a day; the model wrote one anyway (2026-07-17).
    reply = (
        '{"facts": {"start_date": {"value": "2026-07-17", "quote": "일한 지 3개월쯤"}, '
        '"dismissal_date": {"value": "2026-10-16", "quote": "어제"}}}'
    )
    message = "사장님이 어제 문자로 내일부터 나오지 말래요. 일한 지 3개월쯤 됐어요."
    facts = extract_facts(message, ISSUES_BY_ID["dismissal"], _client(reply), "model", today="2026-10-17")[0]
    assert facts == {"dismissal_date": "2026-10-16"}
    # A quote that is not in the message does not count either.
    reply = '{"facts": {"dismissal_date": {"value": "2026-10-16", "quote": "10월 16일"}}}'
    assert extract_facts("해고됐어요", ISSUES_BY_ID["dismissal"], _client(reply), "model")[0] == {}


def test_counts_of_days_are_not_dates_and_dates_without_a_year_are_this_year():
    message = "퇴사하고 14일이 지났는데도 퇴직금을 안 줘요. 계약은 8월 31일에 끝났어요."
    reply = (
        '{"facts": {"end_date": {"value": "2023-10-03", "quote": "퇴사하고 14일이 지났는데도"}, '
        '"start_date": {"value": "2023-08-31", "quote": "8월 31일"}}}'
    )
    facts = extract_facts(message, ISSUES_BY_ID["severance"], _client(reply), "model", today="2026-10-17")[0]
    assert facts == {"start_date": "2026-08-31"}
    # "올해", "내년" are counted from today, whatever year the model wrote.
    reply = '{"facts": {"contract_end": {"value": "2023-12-31", "quote": "올해 12월 31일에 계약이 끝나는데"}}}'
    message = "올해 12월 31일에 계약이 끝나는데 월세를 올려 달래요"
    assert extract_facts(message, ISSUES_BY_ID["renewal"], _client(reply), "model", today="2026-10-17")[0] == {"contract_end": "2026-12-31"}
    reply = '{"facts": {"contract_end": {"value": "2026-03-31", "quote": "내년 3월 31일"}}}'
    assert extract_facts("계약은 내년 3월 31일에 끝나요", ISSUES_BY_ID["renewal"], _client(reply), "model", today="2026-10-17")[0] == {"contract_end": "2027-03-31"}


def test_a_fact_needs_words_from_the_message_and_an_amount_above_zero():
    message = "전세 계약이 끝났는데 집주인이 돈이 없다며 보증금을 못 준대요."
    reply = '{"facts": {"moved_out": {"value": "네", "quote": "이사했어요"}, "deposit": {"value": "0", "quote": "보증금"}}}'
    assert extract_facts(message, ISSUES_BY_ID["deposit_return"], _client(reply), "model")[0] == {}


def test_a_model_names_the_issue_when_no_keyword_does():
    answer, calls = _answer_recorder()
    turn = advance(
        "점장이 이번 주까지만 나오라고 했어요", None, None, False,
        extract=lambda m, i: ({}, None), answer=answer, classify=lambda m: (ISSUES_BY_ID["dismissal"], None),
    )
    assert turn["action"] == "ask" and turn["case"]["issue"] == "dismissal"


def test_the_deadline_fact_and_draft_follow_the_weekend_rule():
    from legal_agentic_rag.case import derived_lines
    from legal_agentic_rag.documents import make_documents

    facts = {"workplace_size": "5명 이상", "dismissal_date": "2026-10-16"}
    # 2027-01-16 is a Saturday: on Sunday the remedy is still open until Monday.
    line = [l for l in derived_lines(facts, "2027-01-17") if "구제신청 기한" in l][0]
    assert line.endswith("2027-01-16까지 (주말이라 2027-01-18까지, 민법 제161조)")
    drafts = make_documents("dismissal", facts, "2027-01-17")
    assert "2027년 1월 18일까지" in drafts[0].how_to_send[1]
    assert "지났을 수 있음" in [l for l in derived_lines(facts, "2027-01-20") if "구제신청 기한" in l][0]
    assert make_documents("dismissal", facts, "2027-01-20")
    assert make_documents("dismissal", facts, "2027-01-26") == []


def test_what_the_person_wants_made_rides_with_the_case_to_the_answer():
    answer = lambda question, facts, articles: {"status": "ANSWERED"}
    turn = advance(
        "보증금 안 돌려줘서 내용증명 써 줘", None, None, False,
        extract=lambda m, i: ({}, "document"), answer=answer,
    )
    assert turn["action"] == "ask" and turn["case"]["wants"] == "document"
    done = advance("", turn["case"], None, True, extract=lambda m, i: ({}, None), answer=answer)
    assert done["wants"] == "document" and done["documents"]
    # A follow-up in the answered case is a question again.
    later = advance("그럼 어디에 신청하나요?", done["case"], None, False, extract=lambda m, i: ({}, None), answer=answer)
    assert later["wants"] is None


def test_what_is_wanted_comes_back_without_a_case():
    turn = advance(
        "계약서 점검해 줘", None, None, False,
        extract=lambda m, i: ({}, None), answer=lambda q, f, a: {"status": "ANSWERED"},
        classify=lambda m: (None, "contract_check"),
    )
    assert turn["case"] is None and turn["wants"] == "contract_check"


def test_only_known_wants_are_read():
    reply = '{"facts": {}, "wants": "lawsuit"}'
    assert extract_facts("해고됐어요", ISSUES_BY_ID["dismissal"], _client(reply), "model") == ({}, None)
    reply = '{"facts": {}, "wants": "document"}'
    assert extract_facts("해고됐어요", ISSUES_BY_ID["dismissal"], _client(reply), "model") == ({}, "document")
    assert Case.from_dict({"issue": "dismissal", "question": "해고", "wants": "x"}).wants is None
