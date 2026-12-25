from legal_agentic_rag.numbers import check_numbers

FACTS = ["해고 통보일: 2026-10-16", "보증금: 200000000", "부당해고 구제신청 기한(계산, 해고일부터 3개월): 2027-01-16까지"]


def test_dates_and_amounts_from_facts_sources_and_today_are_backed():
    sources = [{"text": "이 법은 2027년 6월 10일부터 시행한다. 보증금 5,500만원 이하"}]
    answer = "2026년 10월 16일에 해고되었고 1월 16일까지 신청하세요. 보증금 2억원, 기준 5,500만원, 시행 2027-06-10, 오늘 10월 17일."
    assert check_numbers(answer, FACTS, sources, today="2026-10-17").unverified == []


def test_anything_else_is_unverified():
    check = check_numbers("2026년 1월 15일까지 신청하고 2,400,000원을 청구하세요.", FACTS, [], today="2026-10-17")
    assert check.unverified == ["2026-01-15", "2,400,000원"]


def test_a_precedents_decision_date_is_backed_by_its_file_name():
    """The answer prompt heads a precedent with its decision date, which its text lacks."""
    from legal_agentic_rag.numbers import check_numbers

    source = {
        "text": "임차인이 이의를 제기하면 ...",
        "metadata": {"authority_type": "precedent", "source_path": "precedent-kr-main/민사/대법원/대법원_2002-09-04_2001다64615.md"},
    }
    assert check_numbers("대법원 2002. 9. 4. 선고 2001다64615 판결", [], [source]).unverified == []
    assert check_numbers("대법원 2003. 9. 4. 선고 판결", [], [source]).unverified == ["2003-09-04"]
