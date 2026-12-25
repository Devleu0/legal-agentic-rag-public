from pathlib import Path

import pytest

from legal_agentic_rag.articles import lookup_articles, normalize_query, precedent_counts
from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.graph import KnowledgeGraph, build_graph_store


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("민법 제750조", "민법 제750조"),
        ("민법 750조", "민법 제750조"),
        ("민법 750", "민법 제750조"),
        ("민법 제 750조", "민법 제 750조"),
        ("근로기준법 76의2", "근로기준법 제76조의2"),
        ("근로기준법 76조의 2", "근로기준법 제76조의2"),
    ],
)
def test_normalize_query_spells_article_numbers_like_laws(query, expected):
    assert normalize_query(query) == expected


def _chunk(chunk_id, document_id, title, article, text, authority_type="statute", path=None, **extra):
    return {
        "id": chunk_id,
        "text": text,
        "metadata": {
            "document_id": document_id,
            "document_title": title,
            "authority_type": authority_type,
            "source_path": path or f"{title}.md",
            "article_number": article,
            **extra,
        },
    }


def test_lookup_returns_article_text_and_citing_precedents_once_per_document(tmp_path: Path):
    chunks = [
        _chunk("aa" * 32, "civil", "민법", "제750조",
               "##### 제750조 (불법행위의 내용)\n고의 또는 과실로 인한 위법행위로 타인에게 손해를 가한 자는 그 손해를 배상할 책임이 있다.",
               section_path="제3편 채권 › 제5장 불법행위"),
        _chunk("ee" * 32, "civil", "민법", "제751조",
               "##### 제751조 (재산 이외의 손해의 배상)\n타인의 신체, 자유 또는 명예를 해하거나 기타 정신상 고통을 가한 자는 재산 이외의 손해에 대하여도 배상할 책임이 있다.",
               section_path="제3편 채권 › 제5장 불법행위"),
        _chunk("ff" * 32, "civil", "민법", "제741조",
               "##### 제741조 (부당이득의 내용)\n법률상 원인없이 타인의 재산 또는 노무로 인하여 이익을 얻고 이로 인하여 타인에게 손해를 가한 자는 그 이익을 반환하여야 한다.",
               section_path="제3편 채권 › 제4장 부당이득"),
        _chunk("bb" * 32, "case-old", "손해배상", "",
               "【참조조문】 민법 제750조\n피고는 원고에게 손해를 배상하라.",
               "precedent", "precedent-kr-main/민사/대법원/대법원_1991-02-26_90다6576.md"),
        _chunk("cc" * 32, "case-old", "손해배상", "",
               "【판결요지】 민법 제750조에 따른 책임이 인정된다. 원심을 유지한다.",
               "precedent", "precedent-kr-main/민사/대법원/대법원_1991-02-26_90다6576.md"),
        _chunk("dd" * 32, "case-new", "손해배상(기)", "",
               "【참조조문】 민법 제750조\n원고의 청구를 기각한다.",
               "precedent", "precedent-kr-main/민사/대법원/대법원_2020-05-14_2019다1.md"),
    ]
    build_chunk_store(chunks, tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)

    result = lookup_articles(
        "민법 750",
        KnowledgeGraph.load(tmp_path / "graph.sqlite3"),
        ChunkStore(tmp_path / "chunks.sqlite3"),
    )

    assert result["query"] == "민법 제750조"
    [article] = result["articles"]
    assert (article["title"], article["article_number"]) == ("민법", "제750조")
    assert article["versions"][0]["section_path"] == "제3편 채권 › 제5장 불법행위"
    assert article["versions"][0]["heading"] == "불법행위의 내용"
    # Same chapter only: 제751조 yes, 제741조 (부당이득 chapter) no.
    assert article["same_chapter"] == [{"title": "민법", "article_number": "제751조", "heading": "재산 이외의 손해의 배상"}]
    cited_by = article["cited_by"]
    assert cited_by["precedent_documents"] == 2
    assert [p["decision_date"] for p in cited_by["recent_precedents"]] == ["2020-05-14", "1991-02-26"]
    assert cited_by["recent_precedents"][1]["case_number"] == "90다6576"
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    sources = store.get(["aa" * 32, "bb" * 32])
    assert precedent_counts(sources, KnowledgeGraph.load(tmp_path / "graph.sqlite3"), store) == {"aa" * 32: 2}


def test_lookup_reports_laws_the_data_does_not_have(tmp_path: Path):
    build_chunk_store(
        [_chunk("aa" * 32, "civil", "민법", "제1조", "##### 제1조 (법원)\n민사에 관하여 법률에 규정이 없으면 관습법에 의한다.")],
        tmp_path / "chunks.sqlite3",
    )
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)

    result = lookup_articles(
        "우주이민 특별법 5조",
        KnowledgeGraph.load(tmp_path / "graph.sqlite3"),
        ChunkStore(tmp_path / "chunks.sqlite3"),
    )

    assert result["articles"] == []
    assert result["unknown_laws"] == ["특별법"]
