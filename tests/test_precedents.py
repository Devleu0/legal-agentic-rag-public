import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from legal_agentic_rag import main, precedent_citations
from legal_agentic_rag.citations import precedent_details
from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.graph import KnowledgeGraph, build_graph_store
from legal_agentic_rag.parser import iter_chunks
from legal_agentic_rag.precedent_citations import CitedCase, PrecedentCitations, parse_cited_cases
from legal_agentic_rag.precedents import extract_order, lookup_precedent, result_label, similar_cases


def _case(court, date, number, name, summary="", holding="", articles="", cases="", order="상고를 기각한다.", field="민사", kind="민사"):
    parts = [
        "---",
        "판례일련번호: 1",
        f"사건번호: {number}",
        f"사건명: {name}",
        f"법원명: {court}",
        f"사건종류: {kind}",
        f"출처: https://www.law.go.kr/case/{number}",
        f"선고일자: {date}",
        "---",
        f"# {name}",
    ]
    for heading, text in (("판시사항", summary), ("판결요지", holding), ("참조조문", articles), ("참조판례", cases)):
        if text:
            parts += [f"## {heading}", text]
    parts += ["## 판례내용", "【주    문】", order, "【이    유】", "이 사건 상고는 이유 없다."]
    return f"precedent-kr-main/{field}/{court}/{court}_{date}_{number}.md", "\n".join(parts) + "\n"


FILES = [
    _case("대법원", "2015-03-12", "2014다1", "손해배상(기)", "불법행위의 성립 요건", "고의 또는 과실로 손해를 가한 자는 배상할 책임이 있다."),
    _case(
        "대법원", "2020-05-14", "2019다22", "대여금", "이자 약정의 효력", "약정 이자는 제한 범위에서 유효하다.",
        "민법 제750조 / 민법 제2조", "대법원 2015. 3. 12. 선고 2014다1 판결 / 대법원 1999. 1. 1. 선고 98다999 판결",
    ),
    _case(
        "서울고등법원", "2021-01-01", "2020나3", "손해배상", "항소심 판단", "참조 판결에 따른다.", cases="2014다1 판결",
        order="1. 피고는 원고에게 1,000,000원을 지급하라.\n2. 원고의 나머지 청구를 기각한다.",
    ),
    _case("대법원", "2022-02-02", "2021다4", "임대차", "보증금 반환"),
    # The same case number in another court: "2014다1" must not be guessed for it.
    _case("서울행정법원", "2016-06-06", "2014다1", "다른 사건", "다른 법원", field="행정"),
]
STATUTE = "---\n제목: 민법\n시행일자: 2024-01-01\n---\n# 민법\n##### 제750조 (불법행위의 내용)\n고의 또는 과실로 타인에게 손해를 가한 자는 배상할 책임이 있다.\n"
FIRST = "precedent-kr-main/민사/대법원/대법원_2015-03-12_2014다1.md"
CITING = "precedent-kr-main/민사/대법원/대법원_2020-05-14_2019다22.md"
LAST = "precedent-kr-main/민사/대법원/대법원_2022-02-02_2021다4.md"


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
    return SimpleNamespace(
        raw=raw,
        tmp=tmp_path,
        store_path=store_path,
        store=ChunkStore(store_path),
        graph=KnowledgeGraph.load(tmp_path / "graph.sqlite3"),
    )


def _id(corpus, court, number):
    return next(
        document_id
        for document_id, path in corpus.store.precedent_documents().items()
        if f"/{court}/" in path and path.endswith(f"_{number}.md")
    )


@pytest.mark.parametrize(
    ("order", "label"),
    [
        ("상고를 기각한다.\n상고비용은 원고가 부담한다.", "상고 기각"),
        ("원심판결을 파기하고, 사건을 서울고등법원에 환송한다.", "파기 환송"),
        ("원심판결 중 피고 패소 부분을 파기하고, 이 부분 사건을 부산고등법원에 환송한다.\n원고의 나머지 상고를 기각한다.", "일부 파기 환송"),
        ("원심판결을 파기한다.\n피고인은 무죄.", "원심 파기"),
        ("항소를 기각한다.\n항소비용은 원고가 부담한다.", "항소 기각"),
        ("원고의 청구를 기각한다.\n소송비용은 원고가 부담한다.", "원고 패소"),
        ("1. 피고는 원고에게 50,000,000원을 지급하라.\n2. 소송비용은 피고가 부담한다.", "원고 승소"),
        ("1. 피고는 원고에게 1,000,000원을 지급하라.\n2. 원고의 나머지 청구를 기각한다.", "일부 승소"),
        ("피고가 2020. 1. 1. 원고에 대하여 한 과세처분을 취소한다.", "원고 승소"),
        ("이 사건 소를 각하한다.", "소 각하"),
        ("피고인을 징역 1년에 처한다.", "유죄"),
        ("피고인은 무죄.", "무죄"),
        ("공소를 기각한다.", "공소 기각"),
        ("심판대상조항은 헌법에 위반된다.", "위헌"),
        ("이 사건 청구를 기각한다.", None),
        ("", None),
    ],
)
def test_result_label_is_a_rule_over_the_order(order, label):
    assert result_label(order) == label


def test_extract_order_cuts_between_order_and_reasons():
    full = "【원고, 상고인】 갑\n【주    문】\n상고를 기각한다.\n상고비용은 원고가 부담한다.\n【이    유】\n상고이유를 본다."
    assert extract_order(full) == "상고를 기각한다.\n상고비용은 원고가 부담한다."
    assert extract_order("【주 문】\n상고를 기각한다.") == "상고를 기각한다."
    assert extract_order("이유만 있는 글") == ""


def test_parse_cited_cases_reads_court_date_and_skips_reporter_volumes():
    text = "## 참조판례\n대법원 2012. 3. 29. 선고 2011다12345 판결(공2012상, 700) / 서울고등법원 2019. 1. 2. 선고 2018나999 판결 / 98다5"
    assert parse_cited_cases(text) == [
        CitedCase("2011다12345", "대법원", "2012-03-29"),
        CitedCase("2018나999", "서울고등법원", "2019-01-02"),
        CitedCase("98다5", "", ""),
    ]


def test_citation_index_is_idempotent_and_resolves_only_unambiguous_cases(corpus):
    output = corpus.tmp / "citations.sqlite3"
    first = precedent_citations.build(corpus.store_path, output)
    # 2019다22 lists 2014다1 (dated: ours) and 98다999 (not ours); 2020나3 lists 2014다1 with
    # no date, which two of our files carry: left unresolved rather than guessed.
    assert first == {
        "citations": 3, "resolved": 1, "unresolved": 2, "citing_documents": 2, "cited_documents": 1,
        "overrulings": 0, "overrulings_resolved": 0, "overruled_documents": 0, "overruling_documents": 0,
    }
    assert precedent_citations.build(corpus.store_path, output) == first
    assert precedent_citations.build(corpus.store_path, output, rebuild=True) == first

    index = PrecedentCitations.load(output)
    assert index.cited_by(_id(corpus, "대법원", "2014다1")) == [_id(corpus, "대법원", "2019다22")]
    assert [item["case_number"] for item in index.cites(_id(corpus, "대법원", "2019다22"))] == ["2014다1", "98다999"]


def test_citation_index_resumes_from_its_checkpoint(corpus):
    output = corpus.tmp / "citations.sqlite3"
    precedent_citations.build(corpus.store_path, output)
    connection = sqlite3.connect(output)
    connection.execute("DELETE FROM meta WHERE key = 'complete'")
    connection.execute("INSERT INTO meta VALUES ('checkpoint', 'precedent-kr-main/민사/서울고등법원/')")
    connection.commit()
    connection.close()
    assert precedent_citations.build(corpus.store_path, output)["citations"] == 3


def test_missing_or_unfinished_index_loads_as_none(tmp_path):
    assert PrecedentCitations.load(None) is None
    assert PrecedentCitations.load(tmp_path / "none.sqlite3") is None
    unfinished = tmp_path / "half.sqlite3"
    connection = sqlite3.connect(unfinished)
    connection.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.close()
    assert PrecedentCitations.load(unfinished) is None


class FakeQdrant:
    def __init__(self, paths, fail=False):
        self.paths = paths
        self.fail = fail
        self.retrieved = []

    def retrieve(self, collection_name, ids, with_vectors):
        if self.fail:
            raise ConnectionError("down")
        self.retrieved.append(ids)
        return [SimpleNamespace(vector=[0.1, 0.2])]

    def query_points(self, **kwargs):
        assert kwargs["query"] == [0.1, 0.2]
        return SimpleNamespace(points=[SimpleNamespace(payload={"source_path": path}) for path in self.paths])


def test_view_has_highlights_ruling_citations_similar_and_articles(corpus):
    output = corpus.tmp / "citations.sqlite3"
    precedent_citations.build(corpus.store_path, output)
    vectors = FakeQdrant([FIRST, CITING, CITING, LAST])

    view = lookup_precedent(
        corpus.store, corpus.graph, PrecedentCitations.load(output),
        document_id=_id(corpus, "대법원", "2014다1"), raw_dir=corpus.raw, vector_client=vectors, collection="legal",
    )

    assert (view["court"], view["decision_date"], view["case_number"]) == ("대법원", "2015-03-12", "2014다1")
    assert view["document_title"] == "손해배상(기)"
    assert view["case_type"] == "민사"
    assert view["source_url"] == "https://www.law.go.kr/case/2014다1"
    assert view["result"] == {"label": "상고 기각", "unclear_text": "주문을 읽어 보세요", "order": "상고를 기각한다."}
    assert [item["heading"] for item in view["highlights"]] == ["판시사항", "판결요지"]
    assert [section["key"] for section in view["sections"]] == ["summary", "holding", "order", "full"]
    assert view["cited_by"]["available"] and view["cited_by"]["count"] == 1
    assert view["cited_by"]["precedents"][0]["case_number"] == "2019다22"
    # The stored vector of this document's own summary chunk was read back; nothing was embedded.
    assert len(vectors.retrieved) == 1
    # Never the document itself, each other document once.
    assert [item["case_number"] for item in view["similar"]["precedents"]] == ["2019다22", "2021다4"]

    citing_view = lookup_precedent(corpus.store, corpus.graph, None, document_id=_id(corpus, "대법원", "2019다22"))
    assert citing_view["referenced_articles"][0] == {"text": "민법 제750조", "lookups": ["민법 제750조"]}
    cites = citing_view["cites"]
    assert [(item["case_number"], bool(item["document_id"])) for item in cites] == [("2014다1", True), ("98다999", False)]
    assert cites[0]["document_id"] == _id(corpus, "대법원", "2014다1")


def test_view_degrades_without_index_qdrant_raw_files_and_graph(corpus):
    document_id = _id(corpus, "서울고등법원", "2020나3")
    for client in (None, FakeQdrant([], fail=True)):
        view = lookup_precedent(corpus.store, None, None, document_id=document_id, raw_dir=corpus.tmp / "no-raw", vector_client=client)
        assert view["cited_by"] == {"available": False, "count": 0, "precedents": []}
        assert view["similar"] == {"available": False, "precedents": []}
        # 사건종류 falls back to the folder the file sits in.
        assert view["case_type"] == "민사"
        assert view["result"]["label"] == "일부 승소"
        assert "1,000,000원을 지급하라" in view["result"]["order"]
        # 2014다1 with no date is ambiguous between two of our files.
        assert view["cites"][0]["document_id"] is None


def test_case_number_lookup_picks_newest_and_lists_the_rest(corpus):
    view = lookup_precedent(corpus.store, corpus.graph, None, case_number="2014다1")
    assert view["court"] == "서울행정법원"
    assert [other["court"] for other in view["other_matches"]] == ["대법원"]
    assert lookup_precedent(corpus.store, None, None, case_number="없는번호") is None
    assert lookup_precedent(corpus.store, None, None, case_number="2099다1") is None
    assert lookup_precedent(corpus.store, None, None, document_id="0" * 64) is None


def test_routes(corpus, monkeypatch):
    settings = SimpleNamespace(
        raw_markdown_dir=corpus.raw, precedent_citations_path=None, qdrant_url="http://127.0.0.1:1", qdrant_collection="legal"
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "_lookup", lambda: (corpus.store, corpus.graph))
    monkeypatch.setattr(main, "_vector_client_or_none", lambda: None)
    main._precedent_citations.cache_clear()
    client = TestClient(main.app)

    document_id = _id(corpus, "대법원", "2021다4")
    body = client.get(f"/precedents/{document_id}").json()
    assert body["case_number"] == "2021다4" and body["cited_by"]["available"] is False
    assert client.get("/precedents", params={"case_number": "2021다4"}).json()["document_id"] == document_id
    assert client.get("/precedents/" + "0" * 64).status_code == 404
    assert client.get("/precedents", params={"case_number": "x"}).status_code == 422
    main._precedent_citations.cache_clear()


def _citation(corpus, path, number, cited, **extra):
    details = precedent_details({"source_path": path})
    document_id = corpus.store.precedent_document_for_path(path)
    return {
        "number": number, "authority_type": "precedent", "document_id": document_id, "source_path": path,
        "document_title": "사건명", "cited_in_answer": cited, **details, **extra,
    }


def test_similar_cases_are_made_by_code_cited_first_and_deduped(corpus):
    other = "precedent-kr-main/민사/서울고등법원/서울고등법원_2021-01-01_2020나3.md"
    citations = [
        _citation(corpus, FIRST, 1, False),
        {"number": 2, "authority_type": "statute", "document_id": "", "source_path": "x"},
        _citation(corpus, other, 3, True, quote="참조 판결에 따른다."),
        _citation(corpus, other, 4, False),
    ]
    cases = similar_cases(citations, corpus.store)
    assert [case["case_number"] for case in cases] == ["2020나3", "2014다1"]
    assert cases[0]["result"] == {"label": "일부 승소", "order": "1. 피고는 원고에게 1,000,000원을 지급하라." + chr(10) + "2. 원고의 나머지 청구를 기각한다."}
    assert cases[0]["summary"] == "항소심 판단" and cases[0]["cited_in_answer"] is True
    assert cases[1]["result"]["label"] == "상고 기각" and cases[1]["court"] == "대법원"
    assert cases[0]["quote"] == "참조 판결에 따른다."


def test_similar_cases_caps_at_five_and_degrades_to_empty(corpus):
    many = [_citation(corpus, path, n, False) for n, path in enumerate([FIRST, CITING, LAST] * 3, start=1)]
    assert len(similar_cases(many, corpus.store)) == 3
    assert similar_cases(many, None) == []
    assert similar_cases(many, SimpleNamespace()) == []
