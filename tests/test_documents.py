from legal_agentic_rag.documents import make_documents

TODAY = "2026-10-17"


def test_the_deposit_letter_is_filled_from_the_facts_and_leaves_the_rest_blank():
    letter, _ = make_documents("deposit_return", {"contract_end": "2026-09-30", "deposit": "200000000", "moved_out": "아니요"}, TODAY)
    assert letter.body.startswith("임대차보증금 반환 청구서")
    assert "보증금 200,000,000원" in letter.body and "2026년 9월 30일 기간 만료로 종료되었습니다" in letter.body
    assert "제3조의3" in letter.body
    assert "[임대인 이름]" in letter.blanks and "[계약 시작일]" in letter.blanks
    assert "2026년 10월 17일" in letter.body  # dated today


def test_before_the_end_the_letter_gives_notice_instead():
    [letter] = make_documents("deposit_return", {"contract_end": "2027-02-28"}, TODAY)
    assert letter.body.startswith("임대차계약 종료 통지서")
    assert "갱신하지 않고 2027년 2월 28일 기간 만료로 종료" in letter.body
    assert "[보증금 금액]" in letter.blanks  # not told, so left for the person


def test_the_wage_petition_cites_the_rule_that_fits_employment():
    [left] = make_documents("unpaid_wages", {"still_employed": "아니요", "unpaid_amount": "2500000", "workplace_size": "5명 이상"}, TODAY)
    assert "2,500,000원" in left.body and "제36조" in left.body and "근로자 수: 5명 이상" in left.body
    [working] = make_documents("unpaid_wages", {"still_employed": "네"}, TODAY)
    assert "제43조" in working.body and "재직 중" in working.body and "[못 받은 금액]" in working.blanks


def test_no_severance_petition_when_none_is_owed():
    assert make_documents("severance", {"start_date": "2025-11-03", "end_date": "2026-10-02", "weekly_hours": "15시간 이상"}, TODAY) == []
    assert make_documents("severance", {"weekly_hours": "15시간 미만"}, TODAY) == []
    [petition] = make_documents("severance", {"start_date": "2023-07-03", "end_date": "2026-09-15", "weekly_hours": "15시간 이상"}, TODAY)
    assert petition.title == "퇴직금 체불 진정서" and "2023년 7월 3일부터 2026년 9월 15일까지" in petition.body
    assert make_documents("renewal", {}, TODAY) == []


def test_the_lease_registration_application_comes_once_the_lease_has_ended():
    letter, application = make_documents("deposit_return", {"contract_end": "2026-09-30", "deposit": "200000000"}, TODAY)
    assert application.id == "lease_registration" and "제3조의3" in application.body
    assert "임차보증금: 200,000,000원" in application.body and "2026년 9월 30일 기간 만료로 종료" in application.body
    assert "[전입신고한 날짜]" in application.blanks
    assert [d.id for d in make_documents("deposit_return", {"contract_end": "2027-02-28"}, TODAY)] == ["deposit_letter"]


def test_the_remedy_application_only_where_it_can_still_be_filed():
    facts = {"workplace_size": "5명 이상", "start_date": "2025-03-04", "dismissal_date": "2026-10-16", "written_notice": "아니요", "monthly_wage": "2500000"}
    [form] = make_documents("dismissal", facts, TODAY)
    assert "2026년 10월 16일 해고는 부당해고임을 인정한다" in form.body
    assert "월 2,500,000원" in form.body and "제27조" in form.body and "상시 근로자 수: 5명 이상" in form.body
    assert any("2027년 1월 16일까지" in line for line in form.how_to_send)
    assert make_documents("dismissal", {**facts, "workplace_size": "4명 이하"}, TODAY) == []
    assert make_documents("dismissal", {**facts, "dismissal_date": "2026-05-29"}, TODAY) == []  # deadline passed
