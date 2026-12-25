"""Local ordinances by region, the source checks that use the place or agency named, and
the case tracks for money owed and for fines and other dispositions."""

from pathlib import Path

from legal_agentic_rag.case import detect_issue
from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.documents import make_documents
from legal_agentic_rag.plan import make_plan
from legal_agentic_rag.regions import agency_of, named_agencies, ordinance_office, region_keys, region_of
from legal_agentic_rag.retrieval import Retrieval, find_named_cases, search_groups, split_search
from legal_agentic_rag.scope import scope_notice
from legal_agentic_rag.trust import assess_trust
from legal_agentic_rag.verify import Verification

TODAY = "2026-10-17"


def texts(plan):
    return [step.text for step in plan.steps]


# Regions


def test_a_named_district_keeps_to_its_own_and_its_citys_ordinances():
    assert region_keys("대구 동구에서 공사장 소음 규제는?") == ["대구광역시/동구", "대구광역시/_본청"]
    # Without the city, 동구 may be any city's.
    assert "울산광역시/동구" in region_keys("동구 체육시설 이용 제한")
    assert region_keys("집주인이 보증금을 안 돌려줘요") == []


def test_gwangju_is_the_city_unless_written_as_gyeonggi_gwangju_si():
    assert region_keys("광주 북구 청년 월세 지원금")[0] == "광주광역시/북구"
    assert "전남광주통합특별시/_본청" in region_keys("광주에서 쓰레기 종량제 봉투")
    assert region_keys("경기 광주시 주차장 조례") == ["경기도/광주시", "경기도/_본청"]


def test_the_place_set_on_screen_is_used_only_for_local_questions():
    assert region_keys("청년 월세 지원금 받을 수 있나요?", home="광주광역시 북구")[0] == "광주광역시/북구"
    assert region_keys("보증금을 안 돌려줘요", home="광주광역시 북구") == []
    # A place in the question wins over the one set on screen.
    assert region_keys("수원시 출산 지원금", home="광주광역시 북구") == ["경기도/수원시", "경기도/_본청"]


def test_folders_and_agencies_are_read_from_source_paths():
    assert region_of("ordinance-kr-main/대구광역시/동구/조례/체육시설 조례/본문.md") == "대구광역시/동구"
    assert region_of("legalize-kr-main/kr/민법/법률.md") is None
    assert agency_of("admrule-kr-main/재정경제부/국세청/규정.md") == ("재정경제부", "국세청")
    assert named_agencies("법무부 공무원 출장 규정") == ["법무부"]
    assert named_agencies("신청 절차가 궁금해요") == []


def test_an_ordinances_office_comes_from_its_front_matter(tmp_path: Path):
    path = "ordinance-kr-main/경기도/수원시/조례/출산 지원 조례/본문.md"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text("---\n지자체기관명: '경기도 수원시'\n담당부서: '출산보육과'\n---\n# 조례\n", encoding="utf-8")

    assert ordinance_office(tmp_path, path) == {"government": "경기도 수원시", "department": "출산보육과"}
    assert ordinance_office(tmp_path, "ordinance-kr-main/경기도/수원시/조례/없음/본문.md") is None


def test_a_local_question_is_told_where_it_was_searched_or_asked_for_a_place():
    assert scope_notice("수원시 출산 지원금 얼마예요?")["area"] == "local"
    assert "경기도 수원시" in scope_notice("수원시 출산 지원금 얼마예요?")["text"]
    assert "어느 시·군·구" in scope_notice("출산 지원금 얼마예요?")["text"]
    assert scope_notice("출산 지원금 얼마예요?", home="경기도 수원시")["regions"][0] == "경기도/수원시"


# Retrieval


def test_ordinances_keep_to_the_named_region_and_fall_back_when_the_index_has_none():
    calls = []

    def search(k, types, regions=None):
        calls.append((types, regions))
        return [{"id": f"{types[0]}-{regions}", "distance": 0.5, "metadata": {"authority_type": types[0]}}]

    regions = ["대구광역시/동구"]
    groups = search_groups("대구 동구 조례", regions)
    split_search(search, 5, groups, regions)
    assert (("ordinance",), regions) in calls
    assert (("statute",), None) in calls  # only ordinances are kept to the region

    def unindexed(k, types, regions=None):
        return [] if regions else [{"id": types[0], "distance": 0.5, "metadata": {"authority_type": types[0]}}]

    assert len(split_search(unindexed, 5, groups, regions)) == len(groups)


def test_a_case_number_finds_that_precedent_and_an_unknown_one_is_reported(tmp_path: Path):
    def precedent(index, path, title):
        text = f"##### 판시사항\n{title}에 관한 판단의 {index}번째 부분입니다. 충분히 긴 본문입니다."
        metadata = {"document_id": path, "document_title": title, "authority_type": "precedent", "source_path": path}
        return {"id": f"{index:02x}" * 32, "text": text, "metadata": metadata}

    named = "precedent-kr-main/민사/대법원/대법원_2020-01-09_2019다12345.md"
    others = [f"precedent-kr-main/민사/대법원/대법원_2020-01-09_2019다{n}.md" for n in range(5, 60)]
    build_chunk_store(
        [precedent(i, named, "대여금") for i in range(1, 5)]
        + [precedent(i, path, "손해배상") for i, path in enumerate(others, start=5)],
        tmp_path / "chunks.sqlite3",
    )
    store = ChunkStore(tmp_path / "chunks.sqlite3")

    found, unknown = find_named_cases("대법원 2019다12345 판결의 요지는?", store)
    assert len(found) == 3 and unknown == []
    assert find_named_cases("2019다99999 판결은?", store) == ([], ["2019다99999"])
    # Not about a court ruling, and no case type code: not a case number.
    assert find_named_cases("2026년 3월에 해고됐어요", store) == ([], [])


# Trust


def _source(chunk_id, authority_type, path):
    metadata = {"document_title": "규정", "authority_type": authority_type, "source_path": path}
    return {"id": chunk_id, "text": "본문", "distance": 0.4, "metadata": metadata}


def test_a_confirmed_ordinance_of_another_region_does_not_count():
    other = _source("o", "ordinance", "ordinance-kr-main/울산광역시/동구/조례/x/본문.md")
    retrieval = Retrieval(vector_results=[other], regions=["인천광역시/남동구", "인천광역시/_본청"])

    assessment = assess_trust(retrieval, 0.45, Verification(["o"], ["o"]))

    assert assessment.trust_score <= 0.3 and assessment.supporting == []
    assert {"code": "named_source_missing", "names": ["남동구", "인천광역시"]} in assessment.reason_codes


def test_only_the_other_agencys_rule_is_dropped_when_a_statute_also_answers():
    rule = _source("r", "administrative_rule", "admrule-kr-main/외교부/_본부/x.md")
    statute = _source("s", "statute", "legalize-kr-main/kr/민법/법률.md")

    assessment = assess_trust(Retrieval(vector_results=[rule, statute]), 0.45, Verification(["r", "s"], ["r", "s"]), ["법무부"])

    assert assessment.supporting == ["s"]


# Case tracks


def test_a_loan_and_a_fine_are_cases_the_agent_sees_through():
    assert detect_issue("친구한테 빌려준 돈 500만원을 안 갚아요").id == "money_claim"
    assert detect_issue("주차위반 과태료 고지서를 받았는데 억울해요").id == "disposition"
    assert detect_issue("구청에서 영업정지 처분 통지를 받았어요").id == "disposition"


def test_a_loan_past_its_due_day_gets_the_limitation_date_and_the_court_track():
    plan = make_plan("money_claim", {"due_date": "2026-03-31", "claim_amount": "5000000", "has_proof": "아니요"}, today=TODAY)
    assert "2036-03-31까지" in plan.diagnosis[1]
    assert texts(plan)[0].startswith("차용증이 없어도")
    assert any("지급명령" in text for text in texts(plan))
    assert any("5,000,000원은 3,000만원 이하라 소액사건" in text for text in texts(plan))
    assert plan.steps[-1].basis == "민사집행법 제56조"


def test_a_claim_over_thirty_million_is_an_ordinary_lawsuit():
    plan = make_plan("money_claim", {"due_date": "2026-12-31", "claim_amount": "50000000"}, today=TODAY)
    assert "아직 오지 않았습니다" in plan.diagnosis[0]
    assert any("3,000만원이 넘어 일반 민사소송" in text for text in texts(plan))


def test_a_fine_is_objected_to_within_sixty_days():
    plan = make_plan("disposition", {"disposition_kind": "과태료", "notice_date": "2026-10-17"}, today=TODAY)
    assert plan.steps[0].deadline == "2026-12-16까지(통지 받은 날부터 60일)"
    assert all("이의신청" not in text for text in texts(plan))


def test_another_disposition_gets_objection_appeal_and_lawsuit_deadlines():
    facts = {"disposition_kind": "그 밖의 처분", "notice_date": "2026-09-01", "issuer": "시·군·구청"}
    plan = make_plan("disposition", facts, today=TODAY)
    assert plan.steps[0].deadline == "2026-10-01까지(통지 받은 날부터 30일) (오늘 2026-10-17 기준 지남)"
    assert plan.steps[1].deadline == "2026-11-30까지(통지 받은 날부터 90일)"
    assert "시·도지사 소속 행정심판위원회" in texts(plan)[1]
    assert any("집행정지" in line for line in plan.diagnosis)


def test_the_deposit_and_wage_cases_end_with_the_shared_court_track():
    deposit = make_plan("deposit_return", {"contract_end": "2026-09-30", "deposit": "200000000"}, today=TODAY)
    assert any("일반 민사소송" in text for text in texts(deposit))
    wages = make_plan("unpaid_wages", {"still_employed": "아니요", "unpaid_amount": "3000000"}, today=TODAY)
    assert any(text.startswith("진정으로 해결되지 않으면 법원에 지급명령") for text in texts(wages))


def test_a_loan_gets_a_demand_letter_and_a_fine_an_objection():
    loan = make_documents("money_claim", {"claim_amount": "5000000", "due_date": "2026-03-31"}, TODAY)
    assert loan[0].id == "loan_letter" and "5,000,000원" in loan[0].body and "2026년 3월 31일" in loan[0].body
    fine = make_documents("disposition", {"disposition_kind": "과태료", "notice_date": "2026-10-01"}, TODAY)
    assert fine[0].id == "fine_objection" and "2026년 10월 1일" in fine[0].body
    assert make_documents("disposition", {"disposition_kind": "그 밖의 처분"}, TODAY) == []


# Review findings (2026-10-30)


def test_a_home_in_a_building_with_shops_stays_a_home_lease():
    from legal_agentic_rag.scope import commercial_lease

    assert detect_issue("상가주택 2층 원룸 전세 보증금을 안 돌려줘요").id == "deposit_return"
    assert detect_issue("1층이 가게인 빌라 전세 보증금 반환을 못 받았어요").id == "deposit_return"
    assert detect_issue("관리사무실에서 보증금을 못 돌려준대요").id == "deposit_return"
    assert commercial_lease("가게 보증금을 못 돌려받았어요")


def test_labor_and_lease_words_are_not_local_topics():
    for question in ("주휴수당을 안 줘요", "해고예고수당 계산", "출산휴가는 며칠인가요", "전입신고와 확정일자"):
        assert region_keys(question, home="광주광역시 북구") == [], question
    assert region_keys("출산 지원금 얼마예요?", home="광주광역시 북구")[0] == "광주광역시/북구"


def test_gyeonggi_gwangju_is_gwangju_si_when_its_province_is_written():
    assert region_keys("경기도 광주에서 출산지원금")[0] == "경기도/광주시"
    assert region_keys("경기 광주 주차장 조례")[0] == "경기도/광주시"


def test_ones_own_debt_does_not_open_the_lenders_case():
    assert detect_issue("대출금을 안 갚으면 어떻게 되나요?") is None
    assert detect_issue("카드값을 안 갚으면 압류되나요") is None


def test_taxes_insurance_fees_and_police_tickets_are_not_the_disposition_case():
    for message in ("재산세 고지서 과태료가 붙었어요", "건강보험료 과태료 이의제기", "아파트 관리비 과태료",
                    "경찰한테 신호위반 범칙금 딱지를 받았어요"):
        assert detect_issue(message) is None, message
    # 딱지 alone does not make it a fine: both routes stay conditional.
    plan = make_plan("disposition", {"notice_date": "2026-10-01"}, message="주정차 딱지를 받았어요", today=TODAY)
    assert texts(plan)[0].startswith("과태료라면")


def test_a_car_plate_is_not_read_as_a_case_number(tmp_path: Path):
    path = "precedent-kr-main/민사/대법원/대법원_1963-01-01_63다1000.md"
    chunks = [
        {"id": f"{i:02x}" * 32, "text": "##### 판시사항\n어느 판단의 충분히 긴 본문입니다. 다른 문장도 있습니다.",
         "metadata": {"document_id": f"d{i}", "document_title": "손해배상", "authority_type": "precedent",
                      "source_path": path if i == 1 else f"precedent-kr-main/민사/대법원/대법원_1963-01-01_63다{i}.md"}}
        for i in range(1, 60)
    ]
    build_chunk_store(chunks, tmp_path / "chunks.sqlite3")
    store = ChunkStore(tmp_path / "chunks.sqlite3")

    assert find_named_cases("상대 차 34나 1234가 신호를 어긴 사고 사건이에요", store) == ([], [])
    assert find_named_cases("63다1000 차량에 부딪혔어요", store) == ([], [])
    assert len(find_named_cases("대법원 63다1000 판결 요지", store)[0]) == 1


def test_a_deadline_a_few_days_past_may_still_be_open_on_a_holiday():
    # 30 days from 2026-09-15 is Thursday 2026-10-15, two days before TODAY.
    facts = {"disposition_kind": "그 밖의 처분", "notice_date": "2026-09-15"}
    assert "지났을 수 있음" in make_plan("disposition", facts, today=TODAY).steps[0].deadline


def test_a_shop_tenant_who_says_jibjuin_is_still_a_shop_lease():
    for message in ("가게 집주인이 보증금을 안 돌려줘요", "점포 계약 갱신을 집주인이 거절해요",
                    "아파트 상가 1층 가게 보증금을 안 돌려줘요", "상가주택 1층 가게를 임차했는데 보증금을 안 줘요"):
        assert detect_issue(message) is None, message


def test_lenders_and_camera_fines_still_open_their_cases():
    from legal_agentic_rag.case import ISSUES_BY_ID, _fits

    for message in ("빌려준 돈의 이자를 못 받고 있어요", "친구한테 500만원 빌려줬는데 대출 받아서 갚겠다더니 연락이 없어요"):
        assert detect_issue(message).id == "money_claim", message
    assert _fits(ISSUES_BY_ID["money_claim"], "친구가 저한테 진 빚을 안 갚아요")
    assert detect_issue("무인카메라 신호위반 과태료 이의제기하고 싶어요").id == "disposition"


def test_a_case_number_with_a_four_digit_year_needs_no_ruling_word(tmp_path: Path):
    path = "precedent-kr-main/민사/대법원/대법원_2020-01-09_2019다12345.md"
    chunks = [
        {"id": f"{i:02x}" * 32, "text": "##### 판시사항\n어느 판단의 충분히 긴 본문입니다. 다른 문장도 있습니다.",
         "metadata": {"document_id": f"d{i}", "document_title": "대여금", "authority_type": "precedent",
                      "source_path": path if i == 1 else f"precedent-kr-main/민사/대법원/대법원_2020-01-09_2019다{i}.md"}}
        for i in range(1, 60)
    ]
    build_chunk_store(chunks, tmp_path / "chunks.sqlite3")
    store = ChunkStore(tmp_path / "chunks.sqlite3")

    assert len(find_named_cases("2019다12345 사건 내용 알려줘", store)[0]) == 1
    assert len(find_named_cases("2019다 12345 판례", store)[0]) == 1
