from legal_agentic_rag.citations import (
    build_citations,
    cited_numbers,
    is_scheduled,
    normalize_markers,
    suggested_questions,
    user_reasons,
)
from legal_agentic_rag.retrieval import Retrieval
from legal_agentic_rag.trust import TrustAssessment


def _source(chunk_id, title, article="", authority_type="statute", **metadata):
    return {
        "id": chunk_id,
        "text": f"{title} {article}",
        "metadata": {
            "document_title": title,
            "article_number": article,
            "authority_type": authority_type,
            **metadata,
        },
    }


CIVIL = _source("civil-750", "민법", "제750조")
PRECEDENT = _source(
    "case",
    "손해배상(기)",
    authority_type="precedent",
    source_path="precedent-kr-main/민사/대법원/대법원_1991-02-26_90다6576.md",
    사건번호="90다6576",
)
COMMERCIAL = _source("commercial-750", "상법", "제750조")


def test_cited_numbers_reads_single_and_grouped_markers():
    assert cited_numbers("요건은 고의[1]와 손해[2, 3]입니다 [1].") == {1, 2, 3}
    assert cited_numbers(None) == set()


def test_lenticular_markers_become_square_brackets():
    assert normalize_markers("책임이 있습니다【1】. 또한【2，3】") == "책임이 있습니다[1]. 또한[2,3]"
    assert normalize_markers(None) is None


def test_citations_are_numbered_in_answer_order_with_roles():
    named = _source("criminal-21", "형법", "제21조")
    citations = build_citations(
        Retrieval(
            vector_results=[CIVIL, PRECEDENT],
            graph_results=[CIVIL, COMMERCIAL],
            article_results=[named],
        ),
        "근거는 민법 제750조입니다[2].",
    )

    assert [c["number"] for c in citations] == [1, 2, 3, 4]
    assert [c["chunk_id"] for c in citations] == ["criminal-21", "civil-750", "case", "commercial-750"]
    assert [c["found_by"] for c in citations] == ["article", "vector", "vector", "graph"]
    assert [c["cited_in_answer"] for c in citations] == [False, True, False, False]


def test_precedent_citation_has_court_date_and_case_number():
    precedent = build_citations(Retrieval(vector_results=[PRECEDENT]), None)[0]

    assert precedent["court"] == "대법원"
    assert precedent["decision_date"] == "1991-02-26"
    assert precedent["case_number"] == "90다6576"


def test_rejection_help_names_found_articles():
    assessment = TrustAssessment(
        trust_score=0.3, threshold=0.55, label="insufficient", relevance=0.2,
        distinctiveness=0.0, agreement=0.0, authority=0.6, exact_match=False,
        reason_codes=[
            {"code": "unknown_law", "names": ["우주이민특별법"]},
            {"code": "below_threshold", "score": 0.3, "threshold": 0.55},
        ],
    )

    assert user_reasons(assessment) == [
        "질문에 나온 법령을 자료에서 찾지 못했어요. 법령 이름을 확인해 주세요.",
    ]
    only_score = TrustAssessment(
        trust_score=0.5, threshold=0.55, label="insufficient", relevance=0.6,
        distinctiveness=0.5, agreement=0.0, authority=1.0, exact_match=False,
        reason_codes=[{"code": "below_threshold", "score": 0.5, "threshold": 0.55}],
    )
    assert user_reasons(only_score) == ["찾은 자료만으로는 확실하게 답하기 어려워요."]
    assert suggested_questions([PRECEDENT, CIVIL, CIVIL]) == [
        "민법 제750조의 내용은 무엇인가요?",
        "손해배상(기) 판결의 요지는 무엇인가요?",
    ]


def test_a_version_dated_after_today_is_scheduled():
    assert is_scheduled("2027-06-10", today="2026-10-17")
    assert not is_scheduled("2026-10-17", today="2026-10-17")
    assert not is_scheduled("", today="2026-10-17")


def test_a_source_the_answer_names_without_a_marker_counts_as_cited():
    citations = build_citations(
        Retrieval(vector_results=[CIVIL, COMMERCIAL]),
        "손해를 배상해야 합니다(민법 제750조).",
        named=[{"law": "민법", "article": "제750조", "status": "source"}],
    )

    assert [c["cited_in_answer"] for c in citations] == [True, False]


def test_annex_references_name_the_tables_an_article_points_to():
    from legal_agentic_rag.citations import annex_references, renumber_markers

    assert annex_references("층간소음의 기준은 별표 2와 같다. 과태료는 별표 2의 3에 따르고, 별표에 따른다.") == ["별표 2", "별표 2의 3", "별표"]
    assert annex_references("구별표시를 한다. 별표시가 아니다.") == []
    assert renumber_markers("조문[1]과 [2, 3] 및 [9]", {1: 4, 2: 1, 3: 7}) == "조문[4]과 [1, 7] 및 [9]"
    assert renumber_markers(None, {}) is None
