from legal_agentic_rag.crisis import crisis_notices


def test_danger_words_bring_the_emergency_contacts():
    notices = crisis_notices("남편이 때려요. 이혼하고 싶어요")
    assert [n["id"] for n in notices] == ["domestic_violence"]
    assert [c["phone"] for c in notices[0]["contacts"]] == ["112", "1366"]


def test_spaces_do_not_hide_the_words():
    assert [n["id"] for n in crisis_notices("너무 힘들어서 죽고싶어요")] == ["self_harm"]
    assert crisis_notices("죽고 싶", None)[0]["contacts"][0]["phone"] == "109"


def test_an_ordinary_question_gets_none():
    assert crisis_notices("전세 보증금을 안 돌려줘요", None) == []
    for text in (
        "교통사고로 사람이 죽었어요",
        "엄마가 계약서에 서명했어요",
        "형사 고소하려면 어떻게 하나요",
        "임대차 계약을 끝내고 싶어요",
        "남편이 맞벌이인데 연말정산은요",
        "딸이 계약서를 맞게 썼는지 봐 주세요",
        "회사가 월급을 안 줘요. 사장님이 나가라고 했어요",
    ):
        assert crisis_notices(text) == [], text


def _kinds(text):
    return [notice["id"] for notice in crisis_notices(text)]


def test_words_between_who_and_what_do_not_hide_the_danger():
    for text in (
        "남편이 술만 마시면 때려요. 무서워서 이혼하고 싶어요",
        "남편이 저를 때려요",
        "남편이 폭행해요",
        "남편에게 맞았어요",
        "아빠한테 맞고 있어요",
        "남자친구가 때려요",
        "시아버지가 때립니다",
        "데이트폭력 당하고 있어요",
    ):
        assert "domestic_violence" in _kinds(text), text


def test_other_ways_of_saying_it_are_read_too():
    for text in ("더 이상 살고 싶지 않아요", "죽고만 싶어요", "극단적인 선택을 하고 싶어요", "자해했어요", "약 먹고 죽으려고요"):
        assert _kinds(text) == ["self_harm"], text
    for text in ("강간당했어요", "몰카 찍혔어요", "직장 상사가 몸을 만져요", "전남친이 계속 집 앞에서 기다려요"):
        assert _kinds(text) == ["sexual_violence_stalking"], text
    for text in ("아이가 어린이집에서 맞고 왔어요", "아이가 학대당하는 것 같아요"):
        assert _kinds(text) == ["child_abuse"], text


def test_a_threat_from_anyone_brings_the_police():
    notices = crisis_notices("사채업자가 가족을 해치겠다고 해요")
    assert [n["id"] for n in notices] == ["violence_threat"]
    assert [c["phone"] for c in notices[0]["contacts"]] == ["112"]
    assert "violence_threat" in _kinds("전남편이 죽이겠다고 협박해요")
    assert _kinds("감금당했어요") == ["violence_threat"]
