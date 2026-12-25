import hashlib
from pathlib import Path

from legal_agentic_rag.chunk_store import build_chunk_store
from legal_agentic_rag.graph import (
    KnowledgeGraph,
    Reference,
    build_graph_store,
    extract_references,
)
from legal_agentic_rag.parser import parse_markdown_file

KNOWN = {"민법", "형법", "도로교통법", "도로교통법시행령", "공유재산및물품관리법"}


def _id(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _chunk(document_id, title, authority_type, article, text):
    return {
        "id": _id(f"{document_id}:{article or text}"),
        "text": text,
        "metadata": {
            "document_id": document_id,
            "document_title": title,
            "collection": "test",
            "authority_type": authority_type,
            "source_path": f"{document_id}.md",
            "article_number": article,
        },
    }


def _references(text, title="예시 조례", authority_type="ordinance"):
    return extract_references(text, "doc", title, authority_type, KNOWN)


def test_bare_reference_cites_own_document():
    assert _references("##### 제2조\n제1조에 따른다.") == [Reference("제1조", document_id="doc")]


def test_quoted_law_and_continuation_cite_that_law():
    assert _references("「공유재산 및 물품 관리법」 제24조 및 제25조에 따라 제10조의 사용료") == [
        Reference("제24조", title="공유재산및물품관리법"),
        Reference("제25조", title="공유재산및물품관리법"),
        Reference("제10조", document_id="doc"),
    ]


def test_precedent_citations_name_their_law():
    text = "【참조조문】 형법 제268조, 민법 제750조, 제751조 / 도로교통법 시행령 제17조"
    assert _references(text, "대법원 2000다1234", "precedent") == [
        Reference("제268조", title="형법"),
        Reference("제750조", title="민법"),
        Reference("제751조", title="민법"),
        Reference("제17조", title="도로교통법시행령"),
    ]


def test_precedent_bare_reference_without_law_is_dropped():
    assert _references("원심은 제3조를 들었다.", "대법원 2000다1234", "precedent") == []


def test_a_number_with_a_unit_after_의_is_not_a_branch_article():
    articles = [r.article for r in _references("민법 제50조의 1주 근로시간, 제60조의 12일과 제6조의3, 제3조의 2")]
    assert articles == ["제50조", "제60조", "제6조의3", "제3조의2"]
    # A word after a space is not a unit.
    articles = [r.article for r in _references("민법 제3조의2 일부개정, 제6조의3 세입자, 제7조의2 차임")]
    assert articles == ["제3조의2", "제6조의3", "제7조의2"]


def test_same_law_and_old_law_and_decree_parent():
    assert _references("구 민법(2013. 4. 5. 개정되기 전의 것) 제750조와 같은 법 제751조") == [
        Reference("제750조", title="민법"),
        Reference("제751조", title="민법"),
    ]
    assert _references("법 제5조에 따른", "도로교통법 시행령", "statute") == [
        Reference("제5조", title="도로교통법")
    ]


def test_unknown_law_is_kept_as_unresolved_title():
    assert _references("없는특별법 제3조") == [Reference("제3조", title="없는특별법")]


def test_graph_store_links_chunks_and_counts_resolution(tmp_path: Path):
    civil_750 = _chunk("civil", "민법", "statute", "제750조", "##### 제750조\n불법행위")
    ordinance_1 = _chunk("ord", "예시 조례", "ordinance", "제1조", "##### 제1조\n목적")
    ordinance_2 = _chunk(
        "ord", "예시 조례", "ordinance", "제2조",
        "##### 제2조\n제1조와 「민법」 제750조, 없는특별법 제3조에 따른다.",
    )
    precedent = _chunk(
        "case", "대법원 2000다1234", "precedent", "", "【참조조문】 민법 제750조"
    )
    store_path = tmp_path / "chunks.sqlite3"
    build_chunk_store([civil_750, ordinance_1, ordinance_2, precedent], store_path)

    stats = build_graph_store(store_path, tmp_path / "graph.sqlite3", log_every=0)
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")

    assert stats["references"] == 4
    assert stats["resolved_references"] == 3
    assert graph.expand([ordinance_2["id"]]) == sorted([ordinance_1["id"], civil_750["id"]])
    assert graph.expand([precedent["id"]]) == [civil_750["id"]]
    assert graph.expand([precedent["id"]], depth=2) == [civil_750["id"]]
    assert graph.cited_by(civil_750["id"]) == sorted([ordinance_2["id"], precedent["id"]])
    assert graph.cited_by_count(civil_750["id"]) == 2
    assert graph.raw_titles("민법") == ["민법"]
    assert graph.question_articles("민법 제750조와 없는특별법 제3조의 관계") == (
        [("민법", "제750조")],
        ["없는특별법"],
    )


def test_parsed_markdown_graph_can_be_built_and_traversed(tmp_path: Path):
    raw_root = tmp_path / "raw"
    document_dir = raw_root / "legalize-kr-main"
    document_dir.mkdir(parents=True)
    source_path = document_dir / "example.md"
    source_path.write_text(
        "---\n제목: 예시 법률\n---\n"
        "# 예시 법률\n"
        "##### 제1조\n제2조에 따른다.\n"
        "##### 제2조\n내용입니다.\n",
        encoding="utf-8",
    )
    chunks = [chunk.to_dict() for chunk in parse_markdown_file(source_path, raw_root)]
    build_chunk_store(chunks, tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")

    assert len(chunks) == 2
    assert graph.expand([chunks[0]["id"]]) == [chunks[1]["id"]]
    assert graph.expand([chunks[1]["id"]]) == []
