"""Overruled precedents and articles changed after a decision (D-73)."""

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from legal_agentic_rag import main, precedent_citations
from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.citation_status import changed_articles
from legal_agentic_rag.graph import KnowledgeGraph, build_graph_store
from legal_agentic_rag.parser import iter_chunks
from legal_agentic_rag.precedent_citations import (
    CitedCase,
    PrecedentCitations,
    parse_overruled_marks,
    parse_overruling_sentences,
)
from legal_agentic_rag.precedents import lookup_precedent, precedent_statuses, similar_cases


def test_marks_belong_to_the_citation_just_before_them():
    text = (
        "## 참조판례\n\n"
        "대법원 1965. 5. 12.자 64모38 전원합의체 결정(집13-1, 형37), "
        "대법원 1967. 2. 27.자 67모19 결정(카 5209)(변경), 대법원 1968. 10. 8.자 68모45 결정(형결집6, 158), "
        "대법원 1985. 10. 19.자 85모40 결정(공1986, 269)(변경)"
    )
    assert parse_overruled_marks(text) == [
        CitedCase("67모19", "대법원", "1967-02-27"),
        CitedCase("85모40", "대법원", "1985-10-19"),
    ]


def test_marks_read_the_older_wordings_and_ignore_other_parentheses():
    text = (
        "[1] 대법원 1983.8.23 선고 83누157 판결(폐기), \n \n1984.3.27 선고 81누99 판결(일부폐기) / "
        "[2] 대법원 1990. 1. 1. 선고 89다1 판결(판례변경), 1991.1.1. 선고 90다2 판결(공1991, 1, 변경), "
        "1992.2.2. 선고 91다3 판결(변경 전 상호: 주식회사 가) / 1993.3.3. 선고 92다4 판결(변경없음), "
        "1994.4.4. 선고 93다5 판결(변경등록을 포함한다), 1995.5.5. 선고 94다6 판결(동지)"
    )
    assert [case.case_number for case in parse_overruled_marks(text)] == ["83누157", "81누99", "89다1", "90다2"]


def test_a_mark_after_other_text_is_not_read_as_the_citations():
    # "(변경)" here follows a different phrase after a slash, not the citation's own tail.
    text = "대법원 2011. 1. 1. 선고 2010다1 판결 / 도시관리계획결정(변경) 대법원 2012. 2. 2. 선고 2011다2 판결"
    assert parse_overruled_marks(text) == []
    assert parse_overruled_marks("## 참조판례\n\n대법원 2011. 1. 1. 선고 2010다1 판결(동지)") == []


def test_body_sentence_names_the_cases_it_changes():
    text = (
        "원심은 대법원 2000. 1. 1. 선고 99다1 판결을 따랐다. 그러나 대법원 1982. 4. 13. 선고 80도537 판결, "
        "2003. 8. 22. 선고 2003도2807 판결 등은 이 판결의 견해에 배치되는 범위 내에서 이를 모두 변경하기로 한다."
    )
    assert parse_overruling_sentences(text) == [
        CitedCase("80도537", "대법원", "1982-04-13"),
        CitedCase("2003도2807", "", "2003-08-22"),
    ]


def test_body_sentence_ignores_ordinary_changes_and_unnamed_cases():
    assert parse_overruling_sentences("제1심 판결을 위와 같이 변경하기로 하여 주문과 같이 판결한다.") == []
    unnamed = "대법원 1999. 1. 1. 선고 98다1 판결은 사안이 달라 원용하기 적절하지 않다. 종전 판결들은 이 판결의 견해에 배치되는 범위에서 변경한다."
    assert parse_overruling_sentences(unnamed) == []


def _case(court, date, number, name, articles="", cases="", body="이 사건 상고는 이유 없다."):
    parts = ["---", "판례일련번호: 1", f"사건번호: {number}", f"사건명: {name}", f"법원명: {court}", "사건종류: 민사",
             f"출처: https://www.law.go.kr/case/{number}", f"선고일자: {date}", "---", f"# {name}"]
    for heading, text in (("참조조문", articles), ("참조판례", cases)):
        if text:
            parts += [f"## {heading}", text]
    parts += ["## 판례내용", "【주    문】", "상고를 기각한다.", "【이    유】", body]
    return f"precedent-kr-main/민사/{court}/{court}_{date}_{number}.md", "\n".join(parts) + "\n"


OLD_ARTICLES = (
    "민법 제750조 / 민법 제751조 / 없는법 제1조 / "
    "구 민법(2011. 3. 7. 법률 제10429호로 개정되기 전의 것) 제752조"
)
FILES = [
    # Decided 2000, rests on 민법 제750조 (amended 2011), 제751조 (never), and a law we lack.
    _case("대법원", "2000-01-10", "99다1", "옛 판례", OLD_ARTICLES),
    # Overrules 99다1 through its 참조판례 mark.
    _case("대법원", "2010-05-05", "2009다2", "전원합의체", cases="대법원 2000. 1. 10. 선고 99다1 판결(공2000, 1)(변경)"),
    _case("대법원", "2004-04-04", "2003다3", "또 다른 옛 판례"),
    # Overrules 2003다3 only in a sentence of its own text.
    _case("대법원", "2015-06-06", "2014다4", "본문 변경", body="대법원 2004. 4. 4. 선고 2003다3 판결은 이 판결의 견해에 배치되는 범위에서 이를 변경하기로 한다."),
    # Marks 99다1 as overruled, but is older than it: nonsense, dropped.
    _case("대법원", "1999-01-01", "98다9", "앞선 판결", cases="대법원 2000. 1. 10. 선고 99다1 판결(변경)"),
]
STATUTE = (
    "---\n제목: 민법\n시행일자: 2024-01-01\n---\n# 민법\n"
    "##### 제750조 (불법행위의 내용)\n고의 또는 과실로 타인에게 손해를 가한 자는 배상할 책임이 있다. <개정 2011.3.7>\n"
    "##### 제751조 (재산 이외의 손해의 배상)\n타인의 신체, 자유 또는 명예를 해하거나 기타 정신상 고통을 가한 자는 배상할 책임이 있다.\n"
    "##### 제752조 (생명침해로 인한 위자료)\n타인의 생명을 해한 자는 피해자의 직계존속, 직계비속 및 배우자에 대하여는 재산상의 손해없는 경우에도 손해배상의 책임이 있다. <개정 2012.1.1>\n"
)


@pytest.fixture()
def corpus(tmp_path: Path):
    raw = tmp_path / "raw"
    for relative, text in FILES:
        path = raw / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    law = raw / "legalize-kr-main" / "민법.md"
    law.parent.mkdir(parents=True)
    law.write_text(STATUTE, encoding="utf-8")
    store_path = tmp_path / "chunks.sqlite3"
    build_chunk_store([chunk.to_dict() for chunk in iter_chunks(raw)], store_path)
    build_graph_store(store_path, tmp_path / "graph.sqlite3", log_every=0)
    index_path = tmp_path / "citations.sqlite3"
    stats = precedent_citations.build(store_path, index_path)
    return SimpleNamespace(
        raw=raw, tmp=tmp_path, store_path=store_path, index_path=index_path, stats=stats,
        store=ChunkStore(store_path), graph=KnowledgeGraph.load(tmp_path / "graph.sqlite3"),
        index=PrecedentCitations.load(index_path),
    )


def _id(corpus, number):
    return next(did for did, path in corpus.store.precedent_documents().items() if path.endswith(f"_{number}.md"))


def test_index_records_overrulings_from_marks_and_sentences(corpus):
    assert corpus.stats["overrulings"] == 2
    assert corpus.stats["overrulings_resolved"] == 2
    old, other = _id(corpus, "99다1"), _id(corpus, "2003다3")
    # 98다9 is older than 99다1, so it cannot have overruled it.
    assert corpus.index.overruled_by(old) == [
        {"document_id": _id(corpus, "2009다2"), "case_number": "2009다2", "date": "2010-05-05", "source": "reference"}
    ]
    assert corpus.index.overruled_by(other)[0]["source"] == "body"
    assert corpus.index.overruled_by(_id(corpus, "2009다2")) == []


def test_index_without_overrulings_says_nothing(corpus):
    connection = sqlite3.connect(corpus.index_path)
    connection.execute("DELETE FROM meta WHERE key = 'overrulings_complete'")
    connection.commit()
    connection.close()
    assert PrecedentCitations.load(corpus.index_path).overruled_by(_id(corpus, "99다1")) == []


def test_changed_articles_only_claims_what_the_notes_show(corpus):
    found = changed_articles(OLD_ARTICLES, "2000-01-10", corpus.graph, corpus.store)
    # 제751조 has no note, the unknown law cannot be matched, and the old version is skipped.
    assert [(item["law"], item["article"], item["amended_on"]) for item in found] == [("민법", "제750조", "2011-03-07")]
    assert changed_articles("민법 제750조", "2011-03-07", corpus.graph, corpus.store) == []
    assert changed_articles("민법 제750조", "", corpus.graph, corpus.store) == []
    assert changed_articles("민법 제750조", "2000-01-10", None, corpus.store) == []


def test_view_carries_status_and_degrades_without_the_index(corpus):
    view = lookup_precedent(corpus.store, corpus.graph, corpus.index, document_id=_id(corpus, "99다1"))
    status = view["status"]
    assert [item["case_number"] for item in status["overruled_by"]] == ["2009다2"]
    assert status["overruled_by"][0]["court"] == "대법원"
    assert [item["article"] for item in status["changed_articles"]] == ["제750조"]
    bare = lookup_precedent(corpus.store, corpus.graph, None, document_id=_id(corpus, "99다1"))["status"]
    assert bare["overruled_by"] == []


def test_answer_sources_and_similar_cases_carry_status(corpus):
    path = corpus.store.precedent_documents()[_id(corpus, "99다1")]
    citations = [
        {"authority_type": "precedent", "document_id": _id(corpus, "99다1"), "source_path": path, "case_number": "99다1",
         "court": "대법원", "decision_date": "2000-01-10", "document_title": "옛 판례"},
        {"authority_type": "statute", "document_id": "x", "source_path": "legalize-kr-main/민법.md"},
    ]
    statuses = precedent_statuses(citations, corpus.store, corpus.index, corpus.graph)
    assert list(statuses) == [_id(corpus, "99다1")]
    assert statuses[_id(corpus, "99다1")]["overruled_by"][0]["case_number"] == "2009다2"
    cases = similar_cases(citations, corpus.store, statuses)
    assert cases[0]["status"]["overruled_by"][0]["case_number"] == "2009다2"
    assert similar_cases(citations, corpus.store)[0]["status"] == {"overruled_by": [], "changed_articles": []}
    assert precedent_statuses(citations, None, corpus.index, corpus.graph) == {}


def test_precedent_route_returns_status(corpus, monkeypatch):
    settings = SimpleNamespace(
        raw_markdown_dir=corpus.raw, qdrant_collection="c", qdrant_url="", precedent_citations_path=corpus.index_path,
        chunk_store_path=corpus.store_path, graph_path=corpus.tmp / "graph.sqlite3", article_dates_path=None,
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "_lookup", lambda: (corpus.store, corpus.graph))
    monkeypatch.setattr(main, "_vector_client_or_none", lambda: None)
    main._precedent_citations.cache_clear()
    body = TestClient(main.app).get(f"/precedents/{_id(corpus, '99다1')}").json()
    main._precedent_citations.cache_clear()
    assert body["status"]["overruled_by"][0]["case_number"] == "2009다2"
    assert body["status"]["changed_articles"][0]["amended_on"] == "2011-03-07"
