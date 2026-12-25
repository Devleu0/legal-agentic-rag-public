from legal_agentic_rag.answer_check import check_articles, drop_sentences


def _source(title, article, text):
    return {
        "id": f"{title}{article}",
        "text": text,
        "metadata": {"document_title": title, "article_number": article, "authority_type": "statute"},
    }


SOURCES = [
    _source(
        "주택임대차보호법",
        "제3조의3",
        "##### 제3조의3 (임차권등기명령)\n임차인이 제3조의2제2항에 따른 우선변제권을 취득한 경우에는 그 사실",
    ),
    _source("주택임대차보호법", "제10조", "##### 제10조 (강행규정)\n이 법에 위반된 약정은 효력이 없다."),
]


def _statuses(answer):
    return [(m.law, m.article, m.status) for m in check_articles(answer, SOURCES).mentions]


def test_articles_are_sorted_by_whether_a_source_backs_them():
    answer = (
        "「주택임대차보호법」 제3조의3에 따라 임차권등기명령을 신청할 수 있습니다[1]. "
        "같은 법 제3조의2에 따른 우선변제권이 유지되고, 제8조의 최우선변제도 있습니다."
    )
    assert _statuses(answer) == [
        ("주택임대차보호법", "제3조의3", "source"),
        ("주택임대차보호법", "제3조의2", "mentioned"),  # 제3조의3 cites it
        ("주택임대차보호법", "제8조", "unsupported"),
    ]


def test_an_article_of_a_law_no_source_belongs_to_is_unsupported():
    check = check_articles("주택임대차보호법 제10조와 민법 제536조를 함께 보세요.", SOURCES)
    assert [(m.article, m.status) for m in check.mentions] == [("제10조", "source"), ("제536조", "unsupported")]
    assert check.to_dict()["unsupported"] == [{"law": "민법", "article": "제536조", "status": "unsupported"}]


def test_a_citation_in_parentheses_glued_to_a_word_keeps_the_whole_law_name():
    sources = [_source("근로자퇴직급여 보장법", "제4조", "##### 제4조 (퇴직급여제도의 설정)\n사용자는 퇴직급여제도를 설정하여야 한다.")]
    check = check_articles("1년 미만이면 대상이 아닙니다(근로자퇴직급여 보장법 제4조).", sources)
    assert [(m.law, m.status) for m in check.mentions] == [("근로자퇴직급여보장법", "source")]


def test_a_law_named_only_by_its_kind_is_read_as_the_one_source_of_that_kind():
    sources = [_source("가축전염병 예방법 시행규칙", "제24조", "##### 제24조\n출하를 권고할 수 있다.")]
    check = check_articles("정하는 가축전염병(시행규칙 제24조)에 해당합니다. 시행령 제3조도 보세요.", sources)
    # 시행규칙 resolves to the one source title ending that way; no source ends in 시행령.
    assert [(m.law, m.article, m.status) for m in check.mentions] == [("가축전염병예방법시행규칙", "제24조", "source")]


def test_a_bare_article_with_no_law_before_it_is_not_checked():
    assert check_articles("제5조에 따라 처리됩니다.", SOURCES).mentions == []
    assert check_articles(None, SOURCES).mentions == []


def test_a_dropped_sentence_takes_its_citation_marker_with_it():
    answer = "- 이의는 법원에 신청합니다. [4]\n- 7일 안에 소를 제기합니다. [4]\n- 금융기관은 승계합니다. [3][4]"
    kept, dropped, total = drop_sentences(answer, lambda sentence: "7일" in sentence)
    assert kept == "- 이의는 법원에 신청합니다. [4]\n- 금융기관은 승계합니다. [3][4]"
    assert (dropped, total) == (1, 3)


def test_a_kept_sentence_keeps_its_marker_when_the_next_one_is_dropped():
    kept, dropped, _ = drop_sentences("갑입니다. [1] 을은 3년입니다. [2]", lambda s: "3년" in s)
    assert kept == "갑입니다. [1]"
    assert dropped == 1
