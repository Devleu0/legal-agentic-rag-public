"""Problems found in the live test of 2026-10-30 (section 6 of
`git show d0c97ec:docs/capstone/live_test/README.md`; see docs/decisions.md, 옛 자료 찾기)."""

from legal_agentic_rag.case import detect_issue
from legal_agentic_rag.prompts import INTERNAL_LABEL, answer_prompt
from legal_agentic_rag.regions import region_keys
from legal_agentic_rag.scope import scope_notice

HOME = "광주광역시 북구"


def test_the_rule_label_is_kept_out_of_the_answer():
    prompt = answer_prompt("질문", [], facts=["판단(규칙): 5명 이상이라 부당해고 규정이 적용됩니다."])
    assert "머리말은 내부 표시이니 답변에 쓰지 말고" in prompt
    # What the model copies anyway is removed before the answer is shown.
    assert INTERNAL_LABEL.sub("", "판단(규칙)에 의하면, 상시 5명 이상이라 부당해고입니다.") == "상시 5명 이상이라 부당해고입니다."
    assert INTERNAL_LABEL.sub("", "계속 근로 기간(계산): 3개월 9일") == "계속 근로 기간: 3개월 9일"
    assert INTERNAL_LABEL.sub("", "근로기준법 제23조에 따르면 정당한 이유가 필요합니다.") == "근로기준법 제23조에 따르면 정당한 이유가 필요합니다."


def test_a_support_program_or_a_fines_amount_is_not_a_dispute():
    assert detect_issue("광주에 사는 세입자인데 전세보증금 반환보증 보증료를 지원받으려면 어떤 조건이 필요한가요?") is None
    assert detect_issue("광주 북구에서 길고양이에게 밥을 주면 과태료가 얼마인가요?") is None
    # Real disputes stay cases.
    assert detect_issue("보증금을 못 돌려받았어요").id == "deposit_return"
    assert detect_issue("반환보증 가입했는데 집주인이 보증금을 안 돌려줘요").id == "deposit_return"
    assert detect_issue("과태료 고지서를 받았는데 다투고 싶어요").id == "disposition"
    assert detect_issue("과태료 고지서를 받았는데 얼마나 내야 하나요").id == "disposition"


def test_the_place_set_on_screen_covers_support_questions_but_not_legal_ones():
    assert region_keys("아픈 가족을 돌보는 청년인데 시에서 받을 수 있는 지원이 있나요?", home=HOME)[0] == "광주광역시/북구"
    assert region_keys("출산하면 어떤 혜택이 있어요?", home=HOME)
    for question in ("회사에서 해고됐는데 실업급여 받을 수 있나요?", "보증금을 못 돌려받았어요",
                     "주휴수당을 안 줘요", "해고예고수당을 못 받았어요"):
        assert region_keys(question, home=HOME) == [], question
    # Without a place set, a general "지원" question is not asked for one.
    assert scope_notice("시에서 받을 수 있는 지원이 있나요?")["area"] == "other"
    assert scope_notice("시에서 받을 수 있는 지원이 있나요?", home=HOME)["area"] == "local"


def test_a_region_search_gives_ordinances_a_full_quota():
    from legal_agentic_rag.retrieval import search_groups

    assert (("ordinance",), 1.0) in search_groups("광주 북구 조례", ["광주광역시/북구"])
    assert (("ordinance",), 0.6) in search_groups("주민에게 의무를 부과하는 조례를 만들려면?")


def test_a_quoted_ordinance_of_the_place_on_the_subject_counts_as_confirmed():
    from legal_agentic_rag.retrieval import Retrieval
    from legal_agentic_rag.trust import assess_trust, shares_subject
    from legal_agentic_rag.verify import Verification

    question = "광주 사는 대학생인데 학자금대출 이자 지원은 누가 받을 수 있어요?"
    ordinance = {
        "id": "o", "text": "본문", "distance": 0.62,
        "metadata": {"document_title": "광주광역시 대학생 학자금대출 이자 및 신용회복 지원 조례",
                     "authority_type": "ordinance",
                     "source_path": "ordinance-kr-main/광주광역시/_본청/조례/x/본문.md"},
    }
    retrieval = Retrieval(vector_results=[ordinance], regions=["광주광역시/_본청"])
    quoted = Verification(["o"], ["o"], {"o": "학자금대출 이자 지원 대상은 다음 각 호의 요건을"})

    assert assess_trust(retrieval, 0.45, quoted, question=question).trust_score == 0.6
    # Without the question, or for an ordinance on another subject, no floor.
    assert assess_trust(retrieval, 0.45, quoted).trust_score < 0.45
    assert not shares_subject("함안군의 주민 공동이용시설에는 어떤 위원회가 설치되나요?", "함안군 안전관리민관협력위원회 구성 및 운영 조례")
    assert not shares_subject("문경시 공장 부지의 사용허가가 취소되는 경우", "문경시 체육시설 관리 및 운영 조례")
    assert shares_subject("대구 동구의 체육 시설에서 입장 제한", "대구광역시 동구 체육시설 관리 및 운영 조례")


# Second review of this branch (2026-10-31)


def test_received_fines_and_withheld_deposits_stay_cases():
    for message in ("주차위반 과태료가 나왔는데 얼마 내야 하나요?", "구청에서 영업정지 2개월 처분 통보가 왔어요. 어떤 경우에 줄일 수 있나요?",
                    "영업정지 처분을 당했는데 과징금으로 바꾸면 얼마인가요?", "주차 위반 과태료 문자가 왔어요 얼마예요?"):
        assert detect_issue(message).id == "disposition", message
    assert detect_issue("집주인이 보증금을 돌려주지 않아요. 받을 수 있는 지원 제도가 있나요?").id == "deposit_return"


def test_a_follow_up_in_an_open_case_keeps_the_case():
    from legal_agentic_rag.case import ISSUES_BY_ID, _fits

    # Only keyword detection skips subject questions; an open case's follow-up is not checked that way.
    assert _fits(ISSUES_BY_ID["disposition"], "그럼 얼마나 내야 해요?")
    assert _fits(ISSUES_BY_ID["deposit_return"], "그럼 소송 비용을 지원받을 수 있나요?")


def test_wage_allowances_and_job_applications_are_not_local_with_home():
    for question in ("연장근로수당을 못 받았어요", "야간근로수당을 안 줘요", "주휴 수당을 안 줘요", "연차수당 못 받았어요",
                     "휴업수당은 얼마인가요", "회사 채용에 지원을 했는데 합격 취소 통보를 받았어요", "법률 지원을 받을 수 있나요?"):
        assert region_keys(question, home=HOME) == [], question


def test_quote_pieces_must_be_in_order_and_close():
    from legal_agentic_rag.verify import quoted_in

    excerpt = ("제5조(지원 대상) 지원 대상은 다음 각 호와 같다. 1. 관내 거주 청년 2. 대학생 "
               "제6조(제외) 다음 각 호의 사람은 지원에서 제외한다. 1. 공무원")
    assert quoted_in("지원 대상은 다음 각 호와 같다. 1. 관내 거주 청년", excerpt)
    assert not quoted_in("지원 대상은 다음 각 호와 같다. 1. 공무원", excerpt)


def test_title_particles_and_label_markup():
    from legal_agentic_rag.trust import shares_subject

    assert not shares_subject("광주 북구 출산 지원에 대해 알려줘", "광주광역시 북구 소상공인 지원에 관한 조례")
    assert INTERNAL_LABEL.sub("", "**판단(규칙)**: 서면 통지가 없어 효력이 없습니다.") == "서면 통지가 없어 효력이 없습니다."
    assert INTERNAL_LABEL.sub("", "「도로교통법 시행규칙」(규칙) 제3조") == "「도로교통법 시행규칙」(규칙) 제3조"


# Remaining issues (2026-10-31, afternoon)


def test_an_ordinance_whose_title_names_the_subject_is_found_by_title(tmp_path):
    from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
    from legal_agentic_rag.retrieval import find_titled_ordinances

    def chunk(index, title, folder, article):
        path = f"ordinance-kr-main/{folder}/조례/{title}/본문.md"
        metadata = {"document_id": title, "document_title": title, "authority_type": "ordinance",
                    "source_path": path, "article_number": article}
        return {"id": f"{index:02x}" * 32, "text": f"##### {article}\n이 조례의 {article} 본문입니다. 급식 지원의 대상과 방법을 정하는 충분히 긴 문장입니다.", "metadata": metadata}

    build_chunk_store(
        [chunk(1, "광주광역시 광산구 아동급식지원 조례", "광주광역시/광산구", "제2조"),
         chunk(2, "광주광역시 광산구 아동급식지원 조례", "광주광역시/광산구", "제3조"),
         chunk(3, "광주광역시 광산구의회 회의 규칙", "광주광역시/광산구", "제1조")],
        tmp_path / "chunks.sqlite3",
    )
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    distances = lambda ids: {i: (0.5 if i.startswith("01") else 0.6) for i in ids}

    found = find_titled_ordinances("광주 광산구에서 끼니를 거르는 아이들 급식 지원은 누가 받나요?",
                                   ["광주광역시/광산구"], store, distances, set())

    assert [r["metadata"]["article_number"] for r in found] == ["제2조", "제3조"]
    # The council's rules share only the place's name, which does not count.
    assert all("의회" not in r["metadata"]["document_title"] for r in found)


def test_an_ordinance_is_shown_to_the_reader_at_greater_length():
    from legal_agentic_rag.verify import EXCERPT_CHARS, ORDINANCE_EXCERPT_CHARS, excerpt

    body = "가" * 1200
    ordinance = {"text": body, "metadata": {"document_title": "조례", "authority_type": "ordinance"}}
    statute = {"text": body, "metadata": {"document_title": "법률", "authority_type": "statute"}}
    assert len(excerpt(ordinance).split("\n")[1]) == ORDINANCE_EXCERPT_CHARS
    # A long statute without numbered paragraphs is cut at the paragraph budget.
    from legal_agentic_rag.verify import PARAGRAPH_EXCERPT_CHARS

    assert EXCERPT_CHARS < len(excerpt(statute).split("\n")[1]) <= PARAGRAPH_EXCERPT_CHARS


def test_a_long_article_keeps_the_paragraph_the_question_asks_about():
    from legal_agentic_rag.verify import excerpt, quoted_in

    filler = "다음 각 호의 서류를 첨부하여 신청하여야 한다 " * 30
    text = (
        "① 임대차가 끝난 후 보증금이 반환되지 아니한 경우 임차인은 임차권등기명령을 신청할 수 있다. "
        f"② {filler} "
        f"③ {filler} "
        "④ 이 경우 법원은 결정을 송달하여야 한다. "
        "⑤ 임차권등기 이후에는 대항요건을 상실하더라도 이미 취득한 대항력을 상실하지 아니한다. "
        f"⑥ {filler}"
    )
    source = {"text": text, "metadata": {"document_title": "주택임대차보호법", "authority_type": "statute"}}
    shown = excerpt(source, "임차권등기를 마친 뒤 이사해서 대항요건을 상실하면 대항력도 잃나요?")
    assert "⑤ 임차권등기 이후에는" in shown and "① 임대차가 끝난 후" in shown and "…" in shown
    assert quoted_in("임차권등기 이후에는 대항요건을 상실하더라도 이미 취득한 대항력을 상실하지 아니한다", shown)
    # The old cut at 500 letters never reached ⑤.
    assert "⑤" not in excerpt(source)[:520]


def test_a_misspelt_city_is_put_back_from_the_sources():
    from legal_agentic_rag.regions import fix_place_typos

    context = ["광주 사는 대학생인데 학자금대출 이자 지원은?", "광주광역시 대학생 학자금대출 이자 및 신용회복 지원 조례"]
    assert fix_place_typos("강주광역시의 담당 부서에 문의하세요.", context) == "광주광역시의 담당 부서에 문의하세요."
    assert fix_place_typos("서울특별시와 부산광역시", context) == "서울특별시와 부산광역시"
    assert fix_place_typos("강주광역시", ["관계없는 질문"]) == "강주광역시"


def test_a_low_confidence_local_support_question_is_told_to_name_the_support():
    from types import SimpleNamespace

    from legal_agentic_rag.orchestrator import LegalOrchestrator

    assessment = SimpleNamespace(reasons=[], reason_codes=[])
    state = {"question": "우리 구에서 받을 수 있는 지원금이 있나요?", "regions": ["광주광역시/북구"]}
    assert "어떤 지원인지" in LegalOrchestrator._low_confidence_action(state, assessment)
    state.update(question="해고됐는데 어떻게 하나요?", regions=[])
    assert LegalOrchestrator._low_confidence_action(state, assessment).startswith("겪은 일을")


def test_title_matching_ignores_generic_words_and_prefers_whole_words():
    from legal_agentic_rag.regions import subject_match

    question = "대전 유성구 반려견 놀이터 이용 시간은?"
    assert subject_match(question, "대전광역시 유성구 반려동물 놀이터 운영 조례") > subject_match(
        question, "대전광역시 다중이용시설 불법촬영 예방조례"
    )
    # "…지원조례" written without spaces is still only generic words.
    assert subject_match("경기도 수원시 청년 월세 지원 조례 있나요?", "수원시 테크노파크 운영 및 지원조례") == 0


def test_an_article_found_by_title_must_be_close_enough(tmp_path):
    from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
    from legal_agentic_rag.retrieval import find_titled_ordinances

    path = "ordinance-kr-main/광주광역시/광산구/조례/광주광역시 광산구 아동급식지원 조례/본문.md"
    metadata = {"document_id": "d", "document_title": "광주광역시 광산구 아동급식지원 조례", "authority_type": "ordinance",
                "source_path": path, "article_number": "제2조"}
    build_chunk_store([{"id": "aa" * 32, "text": "##### 제2조\n급식 지원의 대상과 방법을 정하는 충분히 긴 문장입니다.", "metadata": metadata}],
                      tmp_path / "chunks.sqlite3")
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    question = "광주 광산구에서 아이들 급식 지원은 누가 받나요?"

    assert find_titled_ordinances(question, ["광주광역시/광산구"], store, lambda ids: {i: 0.55 for i in ids}, set())
    assert find_titled_ordinances(question, ["광주광역시/광산구"], store, lambda ids: {i: 0.7 for i in ids}, set()) == []


def test_only_a_support_question_is_told_to_name_the_support():
    from types import SimpleNamespace

    from legal_agentic_rag.orchestrator import LegalOrchestrator

    state = {"question": "서울 강남구 쓰레기 무단투기 과태료 얼마예요?", "regions": ["서울특별시/강남구"]}
    assert LegalOrchestrator._low_confidence_action(state, SimpleNamespace(reason_codes=[])).startswith("겪은 일을")


def test_the_answer_headings_are_the_ones_the_screen_splits_on():
    """The screen draws the conclusion and steps first by these headings
    (web/src/answerSections.ts); a heading it does not know leaves the answer whole."""
    import re
    from pathlib import Path

    from legal_agentic_rag.prompts import ANSWER_LAYOUT

    screen = (Path(__file__).resolve().parents[1] / "web" / "src" / "answerSections.ts").read_text(encoding="utf-8")
    headings = set(re.findall(r"\*\*([^*]+)\*\*", ANSWER_LAYOUT.split("형식 예시")[0]))
    assert headings == {"결론", "지금 할 일", "내 경우 달라지는 조건", "근거", "확인하지 못한 부분"}
    for heading in headings:
        assert f"'{heading}'" in screen or f"{heading}:" in screen, heading
