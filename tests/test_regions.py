from legal_agentic_rag.regions import asks_local, mentioned_regions


def test_full_and_spoken_names_of_local_governments_are_found():
    assert mentioned_regions("서울 강동구에서 어린이 통학로 지원은?") == ["강동구", "서울특별시"]
    assert "파주시" in mentioned_regions("파주에서 통ㆍ리장으로 임명된 사람의 의무")
    assert "증평군" in mentioned_regions("증평군의회 공무원 징계 절차")
    assert "동구" in mentioned_regions("대구 동구에서 공사장 소음")


def test_everyday_words_are_not_taken_for_places():
    assert mentioned_regions("고양이를 키우는데 이웃이 항의해요") == []
    assert mentioned_regions("예산을 편성하는 절차가 궁금해요") == []
    assert mentioned_regions("서구적인 계약 관행") == []
    assert not asks_local("회사가 해고하려면 며칠 전에 알려야 하나요?")


def test_asking_about_an_ordinance_counts_as_local():
    assert asks_local("주민에게 의무를 부과하는 조례를 만들려면 법률의 위임이 필요한가요?")


def test_short_names_that_are_everyday_words_need_their_full_name():
    # 경기 (경기도), 부여 (부여군), 이천 (이천시), 유성 (유성구) are also everyday words.
    assert not asks_local("축구 경기에서 다쳤는데 치료비는 누가 내나요?")
    assert not asks_local("경기 불황으로 정리해고를 당했어요")
    assert not asks_local("대표이사가 권한을 부여했는지 확인하려면?")
    assert not asks_local("보증금 이천 만원을 돌려받지 못했어요")
    assert "경기도" in mentioned_regions("경기도 공무원 복무 조례")
    assert "부여군" in mentioned_regions("부여군에서 농지 전용 허가를 받으려면")
    assert "이천시" in mentioned_regions("이천시 주차장 조례")
